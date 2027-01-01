"""Generate the 3D-printable Melon Pedal enclosure as STL files.

Variant: HIFIBERRY WEDGE (v0.2). Audio through the HiFiBerry DAC2 ADC Pro HAT on the Pi.

    python3 hardware/enclosure/hifiberry-wedge/make_enclosure.py            # STLs next to this script
    python3 hardware/enclosure/hifiberry-wedge/make_enclosure.py --preview  # + preview PNGs + clearance report
    python3 hardware/enclosure/hifiberry-wedge/make_enclosure.py --footswitches 2   # two-footswitch test lid
    python3 hardware/enclosure/hifiberry-wedge/make_enclosure.py --screen esp32     # 3.5" touch screen (*-esp32.stl)

Needs numpy, scipy and matplotlib (no CAD program).

Shape: a wedge like the BOSS 200 series. 40 mm high at the front (footswitch),
65 mm at the back (jacks); the top slopes about 10.5 degrees toward the player.

Two parts:
  * melon-pedal-tray.stl  floor + four walls. The Pi 4 and the I/O board mount
                          on its floor, the jacks in its back wall.
                          Print UPRIGHT (floor on the bed), no supports.
  * melon-pedal-lid.stl   the sloped top. Encoders, LCD, footswitch and LED
                          mount on it. Print UPSIDE DOWN (top face on the bed).
The lid is held by four M3 screws into heat-set inserts in the tray's corner
bosses; the bosses are tilted so the screws go in square to the lid.

Every dimension is a parameter in the PARAMETERS section. Measure your real
parts (jacks, encoders, footswitch, LCD module) and adjust before printing.

How the mesh is built: each feature is a flat 2D shape (outline minus holes)
extruded through a thickness, so every hole is exact and the files stay small.
A part is several closed shells that overlap a little; slicers (PrusaSlicer,
Bambu Studio, OrcaSlicer, Cura) merge overlapping shells of one object.

Coordinates (mm): x = width (player's left is -x), y = length (front -y,
back/jacks +y), z = up from the underside of the floor.
"""
import argparse
import glob
import math
import os
import struct
import sys

import numpy as np
from matplotlib.path import Path as MplPath
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties, findfont
from scipy.spatial import Delaunay

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = HERE

# =========================================================== PARAMETERS
# --- outer shape -----------------------------------------------------
W, L = 100.0, 135.0          # outside width and length
H_FRONT, H_BACK = 40.0, 65.0 # outside height at the front and back edge
R_CORNER = 5.0               # vertical corner radius
WALL = 3.0                   # wall thickness
FLOOR = 3.0                  # floor thickness
LID_T = 3.0                  # lid thickness (measured square to the lid)
HW, HL = W / 2, L / 2

SLOPE = (H_BACK - H_FRONT) / L
ALPHA = math.atan(SLOPE)     # ~10.5 degrees
C, S = math.cos(ALPHA), math.sin(ALPHA)


def z_top(y):
    """Height of the lid's top surface above y."""
    return H_FRONT + (y + HL) * SLOPE


def z_under(y):
    """Height of the lid's underside (= top edge of the tray walls) above y."""
    return z_top(y) - LID_T / C


# --- lid: controls. Positions are (x, y) seen from straight above ------
# Knob order matches the LCD tiles (2026-12-08): 1 back-left, 2 back-right, 3 front-left, 4 front-right,
# i.e. 1 2 on the row farthest from the player ("top") and 3 4 next to the screen, like K1 K2 / K3 K4 on screen
# v0.3 layout (2026-11-24): 2.8" screen in the middle, the four knobs in a 2 x 2 grid at the back (like the PoC)
KNOBS = [(-24.0, 55.0), (24.0, 55.0), (-24.0, 33.0), (24.0, 33.0)]
ENC_HOLE = 7.6            # EC11 M7 bushing
ENC_POCKET = 13.6         # square pocket under the lid for the EC11 body -> lid is 2 mm there
ENC_LID_T = 2.0
# Footswitches (2026-12-08): 1 = centred (v0.5 layout), 2 = side by side (--footswitches 2).
# Two switches 50 mm apart fit the 100 mm box (25 mm from each side); 60 mm would need a ~120 mm box.
# Each switch gets its own LED straight behind it. Only the lid changes; the tray is the same.
FOOTSWITCHES = 1
FOOT_SPACING = 50.0       # centre-to-centre with 2 footswitches
FOOT_Y = -50.0
FOOT_HOLE = 12.4          # soft-touch footswitch, 12 mm thread
LED_Y = -35.0
LED_HOLE = 6.2            # 3 mm LED chrome bezel (check yours: 5.0-6.5)
LCD_C = (0.0, -3.0)       # LCD window centre
LCD_VIEW = (58.0, 44.0)   # visible window (2.8" ILI9341 active area 57.6 x 43.2, landscape)
LCD_BEZEL = (62.0, 48.0)  # outer recess around the window
LCD_BEZEL_DEPTH = 1.0
LCD_POCKET = (70.0, 51.0) # pocket under the lid for the glass (panel ~69.3 x 50.2); set to your module's glass size
# LCD module mount (2026-12-07): brass standoffs through holes in the lid, nut on the outside, module screwed
# on from below -- as on the PoC V1 build, where printed screw bosses were too flimsy.
# !! NOT MEASURED YET: hole spacing and the board's offset from the window are typical values for the
# 86 x 50 mm 2.8" ILI9341 SPI boards. Measure your module before printing and set these three.
LCD_MOUNT_HOLES = (80.0, 44.0)  # centre-to-centre of the module's 4 corner holes (x across, along the slope)
LCD_MOUNT_OFFSET = (0.0, 0.0)   # board centre minus window centre (the glass is often off-centre on the board)
LCD_MOUNT_HOLE = 3.2            # M3 standoffs (most 2.8" boards have ~3.0 mm holes); 2.4 for M2
KNOB_NUMBER_DX = 11.5     # knob number beside the knob, on the outer side (x sign of the knob)
KNOB_NUMBER_DY = 0.0
LID_SCREWS = [(-44.0, -61.5), (44.0, -61.5), (-44.0, 59.5), (44.0, 59.5)]  # on the top surface
LID_SCREW_HOLE = 3.4
LID_SCREW_HEAD = (6.6, 1.6)   # counterbore diameter, depth (M3 button head sits flush)

# --- tray: lid screw bosses (M3 heat-set inserts) ---------------------
BOSS_D = 8.0
INSERT_HOLE = 4.0         # for M3 x 5.7 brass inserts (check your kit: 4.0-4.2)
INSERT_DEPTH = 9.0        # measured from the lid underside, along the screw
BOSS_CAP = 2.2            # solid end of the tilted boss

# --- tray back wall: jacks (x of centre, hole diameter, inner pocket diameter, label) ---
JACK_Z = 17.0             # jack centre height above the underside
JACKS = [
    (-36.0, 9.5, 18.0, "OUT"),    # 6.35 mm TRS, M9 thread (check: some are 11 mm)
    (-16.0, 11.0, 15.0, "9V"),    # DC-022B 5.5 x 2.1 (check: 8-11 mm)
    (1.0, 6.2, 10.0, "OUT"),      # PJ-392 3.5 mm TRS, M6 thread -> MIDI OUT
    (16.0, 6.2, 10.0, "IN"),      # PJ-392 3.5 mm TRS -> MIDI IN
    (36.0, 9.5, 18.0, "IN"),      # 6.35 mm TRS
]
JACK_WALL_T = 2.0         # wall thickness inside the jack pockets (nut thread length)
LABEL_Z = 29.0            # jack label centre height
MIDI_LABEL = ("MIDI", 8.5, 35.0)  # text, x, z: one word over both MIDI jacks
LABEL_CAP = 3.6           # label capital height
ENGRAVE = 0.6             # engraving depth

# --- Pi 4 (rotated: 85 mm side across the width, GPIO header to the back,
#     USB/Ethernet end to the right wall) ------------------------------
PI_X0 = -41.5             # left board edge; ports end ~1 mm inside the right wall
PI_Y0 = -26.0             # front board edge (GPIO edge is at PI_Y0 + 56)
PI_STANDOFF = 6.0         # Pi board underside above the floor
PI_HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]
PI_PILOT = 2.2            # M2.5 screw self-taps into PETG/ASA
STANDOFF_D = 6.0
USB_CUT_Y = (PI_Y0 + 0.5, PI_Y0 + 35.5)   # both USB stacks (USB 2 centre 9, USB 3 centre 27)
USB_CUT_Z = (FLOOR + PI_STANDOFF - 1.0, FLOOR + PI_STANDOFF + 1.4 + 16.0 + 2.0)
USB_CUT_R = 2.0

# --- I/O board standoffs ---------------------------------------------
IO_BOARD = dict(x=(-39.0, 39.0), y=(35.0, 61.5), hole_inset=3.5, standoff=5.0, pilot=2.5)

# --- vents (vertical slots print without supports) --------------------
VENT_YS = [-20.0 + 5.0 * i for i in range(9)]   # left wall
VENT_Z = (14.0, 36.0)
VENT_W = 2.6
FLOOR_VENTS_X = [-30.0 + 5.0 * i for i in range(9)]
FLOOR_VENT_Y = (PI_Y0 + 10.0, PI_Y0 + 46.0)

SEG = 0.45                # max segment length for circles/arcs
EPS = 0.2                 # overlap between shells of the same part
TOPFLAG = 500.0           # sketch height that means "up to the lid underside"

# --- approximate envelopes of the parts inside, for the clearance check ---
# floor parts: axis-aligned boxes (x0, x1, y0, y1, z0, z1)
_PZ = FLOOR + PI_STANDOFF
FLOOR_PARTS = {
    "Pi 4 board": (PI_X0, PI_X0 + 85, PI_Y0, PI_Y0 + 56, _PZ, _PZ + 1.4),
    "Pi USB + Ethernet": (PI_X0 + 65, PI_X0 + 87.5, PI_Y0 + 1.5, PI_Y0 + 54, _PZ + 1.4, _PZ + 1.4 + 16),
    "HiFiBerry (board + parts)": (PI_X0, PI_X0 + 65, PI_Y0, PI_Y0 + 56, _PZ + 1.4 + 11.5, _PZ + 1.4 + 11.5 + 1.6 + 3.0),
    "HiFiBerry RCA/3.5 jacks (position to verify)": (PI_X0 + 48, PI_X0 + 65, PI_Y0 + 2, PI_Y0 + 54, _PZ + 14.5, _PZ + 14.5 + 11),
    "6.35 jacks (bodies)": (-43.0, 43.0, 40.0, HL - WALL, JACK_Z - 7, JACK_Z + 7),
    "I/O board": (-39.0, 39.0, 35.0, 61.5, FLOOR + 5.0, FLOOR + 6.6),
}
# lid parts: (x, y) centre on the top surface, size along x, size along the slope, depth below the underside
LID_PARTS = {
    "encoder 1": (*KNOBS[0], 13.6, 13.6, 13.0),
    "encoder 2": (*KNOBS[1], 13.6, 13.6, 13.0),
    "encoder 3": (*KNOBS[2], 13.6, 13.6, 13.0),
    "encoder 4": (*KNOBS[3], 13.6, 13.6, 13.0),
    "LCD module": (*LCD_C, 86.0, 50.0, 8.7),     # 2.8" ILI9341 board 86 x 50 x 8.7
}


def set_footswitches(n=FOOTSWITCHES, spacing=FOOT_SPACING):
    """Footswitch and LED positions (FOOT_XYS, LED_XYS) and their LID_PARTS entries."""
    global FOOTSWITCHES, FOOT_SPACING, FOOT_XYS, LED_XYS
    if n not in (1, 2):
        raise ValueError("1 or 2 footswitches")
    xs = [0.0] if n == 1 else [-spacing / 2, spacing / 2]
    half = spacing / 2 + 7.0                          # outer edge of the switch body (14 mm)
    if n == 2 and half > HW - WALL - 1.0:
        raise ValueError(f"footswitch spacing {spacing} mm does not fit the {W:.0f} mm box")
    FOOTSWITCHES, FOOT_SPACING = n, spacing
    FOOT_XYS = [(x, FOOT_Y) for x in xs]
    LED_XYS = [(x, LED_Y) for x in xs]
    for k in [k for k in LID_PARTS if k.startswith(("footswitch", "LED"))]:
        del LID_PARTS[k]
    for i, (f, l) in enumerate(zip(FOOT_XYS, LED_XYS)):
        tag = "" if n == 1 else " " + "AB"[i]
        LID_PARTS["footswitch" + tag] = (*f, 14.0, 14.0, 25.0)
        LID_PARTS["LED" + tag] = (*l, 6.0, 6.0, 8.0)


set_footswitches()

# --- 3.5" touch screen: Waveshare ESP32-S3-Touch-LCD-3.5B, out of its case (--screen esp32) ---
# Sizes from Waveshare's drawing (ESP32-S3-Touch-LCD-3.5B-details-size-1.jpg) unless marked "read off".
# The picture area and the four standoffs are centred on the glass.
# Depths are measured down from the front of the glass, which sits flush with the top of the lid.
SCREEN = "ili9341"
ESP_L = 148.0                     # box length with this screen (the width stays 100 mm)
ESP_GLASS = (92.44, 61.0, 1.1)    # cover glass: width, height, thickness
ESP_GLASS_R = 6.0
ESP_VIEW = (73.44, 48.96)         # picture area
ESP_STANDOFFS = (72.0, 48.5)      # M2 standoffs, centre to centre
ESP_PCB_DEPTH = 7.5               # glass front to the back of the circuit board
ESP_DEPTH = 11.5                  # glass front to the end of the standoffs
ESP_PCB = (77.5, 54.4)            # circuit board (read off the drawing, +-0.5)
ESP_HEADER = (22.5, 42.0, 5.0, 12.5)  # 2-row header: offset towards the back, length, width, depth of its end (read off)
ESP_WIRES = 3.0                   # room behind the header for soldered wires (plug-in jumper wires need ~14)
ESP_CLEAR = 0.25                  # gap around the glass, each side
ESP_TAPE = 0.2                    # thin double-sided tape between the glass and its ledge
ESP_OPENING = (89.6, 57.0)        # hole behind the glass; what is left is the ledge the glass rests on
ESP_NOTCH = (91.4, 44.0)          # wider middle part: the screen's ribbon folds almost to the edge of the glass.
                                  # On both sides, so the board can also be turned 180 degrees
ESP_COLLAR = (93.0, 61.0, 3.0)    # stiffening rim under the lid: outside size, height (0.5 mm clear of each tray wall)
# Two clamp bars hold the board: screwed to the standoffs from below, their feet push on the lid's underside.
ESP_BAR = (8.0, 70.0, 3.0)        # width, length, thickness
ESP_BAR_FOOT = 4.0                # foot length at each end
ESP_BAR_HOLE = 2.4                # M2 x 5
ESP_BAR_HEAD = (4.4, 1.4)         # counterbore for the M2 head
# Power (2027-01-01): a round USB-C power socket in place of the 9 V jack (own 5.1 V / 3 A supply).
# Sockets of this type need an 11-12 mm hole: measure yours.
ESP_POWER = (-11.5, 12.2, 15.0, "USB-C")
# 6.35 mm jacks: Neutrik NMJ6HCD2, soldered to the I/O board. Sizes from Neutrik's drawing ST-NMJ6HCD2.
NMJ_WIDTH = 18.2                  # body width
NMJ_AXIS = 8.13                   # centre of the jack above the top of the circuit board
NMJ_HEIGHT = 15.67                # top of the body above the circuit board
NMJ_DEPTH = 20.6                  # body behind the wall; the 11.4 mm nose in front of it is 3.0 mm long
NMJ_HOLE = 11.6                   # Neutrik: 11.4; a little more because printed holes come out small
# No pocket inside: the wall must be the full 3 mm, as thick as the nose is long, or the nut can't pull it tight.
# x = +-29 keeps the bodies 1.9 mm clear of the lid screw columns in the back corners.
ESP_JACKS = [(-29.0, NMJ_HOLE, NMJ_HOLE, "OUT"), ESP_POWER, (2.0, 6.2, 10.0, "OUT"), (13.5, 6.2, 10.0, "IN"),
             (29.0, NMJ_HOLE, NMJ_HOLE, "IN")]
ESP_MIDI_LABEL = ("MIDI", 7.75, 35.0)
PCB_T = 1.6
# HDMI (2027-01-01): the Pi's HDMI sockets face forward, 54 mm behind the front wall, so a short "micro HDMI plug to
# HDMI panel socket" cable brings HDMI 0 to the right wall. Only in the esp32 tray. The slots fit 25-30 mm screw spacing.
HDMI = None                       # (y, z) of the opening's centre on the right wall
ESP_HDMI = (-39.0, 9.5)
HDMI_HOLE = (15.4, 6.4)           # opening for the plug's metal part
HDMI_SLOT = (10.9, 16.6, 3.2)     # screw slots: inner end, outer end (from the centre), height (#4-40 or M3)
HDMI_POCKET = (38.0, 13.0)        # thin area inside, for the socket's flange
HDMI_WALL_T = 1.6                 # wall left there, so that the plug still goes in all the way
HDMI_LABEL_Z = 20.5


def set_screen(name=SCREEN):
    """"ili9341" = the 2.8" screen above; "esp32" = the 3.5" touch board, in a longer box.

    Everything at the back (jacks, I/O board, Pi, vents) keeps its distance to
    the back wall, so the extra length is free room at the front.
    """
    global SCREEN, L, HL, SLOPE, ALPHA, C, S, LID, KNOBS, FOOT_Y, LED_Y, LID_SCREWS, LCD_C
    global MIDI_LABEL, HDMI, JACKS, LCD_VIEW, LCD_BEZEL, LCD_BEZEL_DEPTH, PI_Y0, USB_CUT_Y, VENT_YS, FLOOR_VENT_Y
    if name == SCREEN:
        return
    if name != "esp32" or SCREEN != "ili9341":
        raise ValueError("set_screen: can only switch from ili9341 to esp32")
    SCREEN = name
    back = (ESP_L - L) / 2        # how far the back wall moves
    L, HL = ESP_L, ESP_L / 2
    SLOPE = (H_BACK - H_FRONT) / L
    ALPHA = math.atan(SLOPE)
    C, S = math.cos(ALPHA), math.sin(ALPHA)
    LID = Frame((0, -S, C), origin=(0, 0, z_top(0.0)))
    # layout, from the front edge: footswitches, LEDs, glass, two knob rows
    FOOT_Y, LED_Y = -HL + 17.5, -HL + 32.5
    LCD_C = (0.0, -HL + 39.0 + ESP_GLASS[1] / 2 * C)
    rows = (HL - 13.0, HL - 35.0)
    KNOBS = [(x, y) for y in rows for x in (-24.0, 24.0)]
    LID_SCREWS = [(x, y + math.copysign(back, y)) for x, y in LID_SCREWS]
    LCD_VIEW = ESP_VIEW
    LCD_BEZEL = (ESP_GLASS[0] + 2 * ESP_CLEAR, ESP_GLASS[1] + 2 * ESP_CLEAR)
    LCD_BEZEL_DEPTH = ESP_GLASS[2] + ESP_TAPE
    JACKS, MIDI_LABEL = ESP_JACKS, ESP_MIDI_LABEL
    IO_BOARD["standoff"] = JACK_Z - NMJ_AXIS - PCB_T - FLOOR      # puts the jacks' centre in the middle of the holes
    IO_BOARD["posts_x"] = (ESP_JACKS[0][0], ESP_JACKS[-1][0])     # plain posts under the jacks instead of back screws
    PI_Y0 += back
    USB_CUT_Y = tuple(y + back for y in USB_CUT_Y)
    FLOOR_VENT_Y = tuple(y + back for y in FLOOR_VENT_Y)
    VENT_YS = [y + back for y in VENT_YS]
    IO_BOARD["y"] = tuple(y + back for y in IO_BOARD["y"])
    for k, (x0, x1, y0, y1, z0, z1) in FLOOR_PARTS.items():
        FLOOR_PARTS[k] = (x0, x1, y0 + back, y1 + back, z0, z1)
    del FLOOR_PARTS["6.35 jacks (bodies)"]
    pcb = FLOOR + IO_BOARD["standoff"] + PCB_T
    for x, _, _, label in (JACKS[0], JACKS[-1]):
        FLOOR_PARTS[f"6.35 jack {label}"] = (x - NMJ_WIDTH / 2, x + NMJ_WIDTH / 2, HL - WALL - NMJ_DEPTH, HL - WALL,
                                             pcb, pcb + NMJ_HEIGHT)
    FLOOR_PARTS["I/O board"] = (*IO_BOARD["x"], *IO_BOARD["y"], pcb - PCB_T, pcb)
    HDMI = ESP_HDMI
    hy, hz = HDMI
    FLOOR_PARTS["HDMI panel socket (size to verify)"] = (18.0, HW - HDMI_WALL_T, hy - 11, hy + 11, hz - 6, hz + 6)
    FLOOR_PARTS["micro HDMI plug in the Pi (size to verify)"] = (PI_X0 + 20, PI_X0 + 32, PI_Y0 - 24, PI_Y0, _PZ - 1, _PZ + 7)
    for i, k in enumerate(KNOBS):
        LID_PARTS[f"encoder {i + 1}"] = (*k, 13.6, 13.6, 13.0)
    del LID_PARTS["LCD module"]
    LID_PARTS["screen board"] = (*LCD_C, *ESP_PCB, ESP_DEPTH - LID_T)
    LID_PARTS["screen header + wires"] = (LCD_C[0], LCD_C[1] + ESP_HEADER[0] * C, ESP_HEADER[1], ESP_HEADER[2],
                                          ESP_HEADER[3] + ESP_WIRES - LID_T)
    for sx, tag in ((-1, "left"), (1, "right")):
        LID_PARTS[f"clamp bar {tag}"] = (LCD_C[0] + sx * ESP_STANDOFFS[0] / 2, LCD_C[1], ESP_BAR[0], ESP_BAR[1],
                                         ESP_DEPTH + ESP_BAR[2] - LID_T)
    set_footswitches(FOOTSWITCHES, FOOT_SPACING)


# ======================================================= 2D geometry
def circle(cx, cy, d):
    r = d / 2
    n = max(24, min(180, int(math.ceil(2 * math.pi * r / SEG))))
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.c_[cx + r * np.cos(t), cy + r * np.sin(t)]


def rrect(cx, cy, w, h, r):
    r = min(r, w / 2 - 1e-6, h / 2 - 1e-6)
    pts = []
    n = max(4, int(math.ceil(0.5 * math.pi * r / SEG)))
    for (sx, sy, a0) in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        ccx, ccy = cx + sx * (w / 2 - r), cy + sy * (h / 2 - r)
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return np.array(pts)


def rect(x0, y0, x1, y1):
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], float)


def arc_band(cx, cy, r_in, r_out, a0, a1):
    """Annular sector (degrees a0..a1)."""
    n = max(6, int(math.ceil(math.radians(a1 - a0) * r_out / SEG)))
    t = np.radians(np.linspace(a0, a1, n + 1))
    outer = np.c_[cx + r_out * np.cos(t), cy + r_out * np.sin(t)]
    inner = np.c_[cx + r_in * np.cos(t[::-1]), cy + r_in * np.sin(t[::-1])]
    return np.vstack([outer, inner])


# ------------------------------------------------------------- text
FONT_DIRS = [os.path.join(HERE, "..", "..", "..", "tools", "fonts"),
             os.path.join(HERE, "..", "..", "..", "..", "melon_plugins", "branding", "fonts")]  # E:\melon_plugins next to E:\melon_pedal


def find_font():
    """Brand font (Fredoka) if found in FONT_DIRS, else matplotlib's DejaVu Sans Bold."""
    for pat in ("Fredoka-SemiBold*.ttf", "Fredoka-Bold*.ttf", "Fredoka*.ttf"):
        for d in FONT_DIRS:
            hits = sorted(glob.glob(os.path.join(d, "**", pat), recursive=True))
            if hits:
                return FontProperties(fname=hits[0], weight="semibold")
    return FontProperties(fname=findfont(FontProperties(family="DejaVu Sans", weight="bold")))


FONT = find_font()


def text_rings(s, cx, cy, cap):
    """Glyph outlines of s, centred at (cx, cy), capital height cap (mm)."""
    tp = TextPath((0, 0), s, size=cap / 0.73, prop=FONT)
    rings = []
    for poly in tp.to_polygons(closed_only=True):
        poly = np.asarray(poly, float)
        if len(poly) > 1 and np.allclose(poly[0], poly[-1]):
            poly = poly[:-1]
        keep = np.r_[True, np.linalg.norm(np.diff(poly, axis=0), axis=1) > 1e-3]
        poly = poly[keep]
        if len(poly) >= 3 and abs(signed_area(poly)) > 1e-4:
            rings.append(poly)
    allp = np.vstack(rings)
    ox = (allp[:, 0].min() + allp[:, 0].max()) / 2
    oy = (allp[:, 1].min() + allp[:, 1].max()) / 2
    return [r - (ox, oy) + (cx, cy) for r in rings]


# ------------------------------------------------- triangulation
def signed_area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)


def _tri_area(pts, tri):
    a, b, c = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
    return 0.5 * np.sum((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))


def triangulate(rings):
    """Triangulate the even-odd region of `rings` (outline first, then holes/islands).

    Conforming Delaunay: boundary segments missing from the triangulation are
    split until every one is a triangulation edge. Returns (points, tris,
    loops); loops[i] lists ring i's point indices with the region on the left.
    """
    rings = [np.asarray(r, float) for r in rings]
    for _ in range(40):
        pts = np.vstack(rings)
        dl = Delaunay(pts)
        if len(dl.coplanar):
            raise RuntimeError("duplicate points in outline")
        tri = dl.simplices
        edges = set()
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edges.update(map(tuple, np.sort(tri[:, [a, b]], axis=1)))
        new_rings, missing, base = [], 0, 0
        for r in rings:
            n = len(r)
            out = []
            for i in range(n):
                out.append(r[i])
                if tuple(sorted((base + i, base + (i + 1) % n))) not in edges:
                    out.append((r[i] + r[(i + 1) % n]) / 2)
                    missing += 1
            new_rings.append(np.array(out))
            base += n
        if not missing:
            break
        rings = new_rings
    else:
        raise RuntimeError("could not recover outline edges")

    paths = [MplPath(r) for r in rings]
    cen = pts[tri].mean(axis=1)
    inside = np.zeros(len(tri), int)
    for p in paths:
        inside += p.contains_points(cen)
    tri = tri[inside % 2 == 1]
    a, b, c = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    tri[cross < 0] = tri[cross < 0][:, [0, 2, 1]]
    tri = tri[np.abs(cross) > 1e-12]

    depth = [sum(paths[j].contains_point(r[0]) for j in range(len(rings)) if j != i) for i, r in enumerate(rings)]
    loops, base = [], 0
    for i, r in enumerate(rings):
        idx = list(range(base, base + len(r)))
        if (signed_area(r) > 0) != (depth[i] % 2 == 0):
            idx = idx[::-1]
        loops.append(idx)
        base += len(r)
    want = sum(abs(signed_area(r)) * (1 if depth[k] % 2 == 0 else -1) for k, r in enumerate(rings))
    got = _tri_area(pts, tri)
    if abs(want - got) > 1e-6 * max(1.0, want) + 1e-6:
        raise RuntimeError(f"triangulation area mismatch {want:.4f} vs {got:.4f}")
    return pts, tri, loops


# ------------------------------------------------------- 3D shells
class Frame:
    """2D sketch plane: point = o + a*u + b*v + d*n (u x v = n)."""

    def __init__(self, n, origin=(0, 0, 0)):
        n = np.asarray(n, float)
        self.n = n / np.linalg.norm(n)
        if abs(self.n[2]) > 0.5:     # (near-)horizontal sketch: u = x
            self.u = np.array([1.0, 0, 0])
            self.v = np.cross(self.n, self.u)
        else:                        # wall sketch, seen from outside: u = right, v = up
            self.u = np.cross(-self.n, [0, 0, 1.0])
            self.v = np.array([0, 0, 1.0])
        self.o = np.asarray(origin, float)

    def to3d(self, p2, d):
        return self.o + p2[:, :1] * self.u + p2[:, 1:2] * self.v + d * self.n


FLAT = Frame((0, 0, 1))
LID = Frame((0, -S, C), origin=(0, 0, z_top(0.0)))   # d = 0 is the lid's top surface


def lid2d(x, y):
    """Top-surface point seen from above at (x, y) -> lid sketch coordinates."""
    return x, y / C


def to_lid_top(V):
    """Lift sketch-height TOPFLAG vertices onto the lid underside."""
    m = V[:, 2] > TOPFLAG - 1
    V[m, 2] = z_under(V[m, 1])
    return V


def extrude(rings, d0, d1, frame=FLAT, to_top=False, vertical_edges=False):
    """Closed shell: even-odd region of rings, from d0 to d1 along the frame normal.

    to_top: vertices sketched at TOPFLAG height end on the sloped lid underside.
    vertical_edges: (lid) the outline (rings[0]) gets vertical side faces
    instead of faces square to the lid, so it lines up with the tray walls.
    """
    pts, tri, loops = triangulate(rings)
    n = len(pts)
    v0, v1 = frame.to3d(pts, d0), frame.to3d(pts, d1)
    if vertical_edges:
        o = np.array(loops[0])
        for V, d in ((v0, d0), (v1, d1)):    # slide along the slope back to the top-surface y
            V[o] += (d * S / C) * frame.v
    verts = np.vstack([v0, v1])
    if to_top:
        verts = to_lid_top(verts)
    faces = [tri[:, ::-1], tri + n]
    for lp in loops:
        a = np.array(lp)
        b = np.roll(a, -1)
        faces.append(np.c_[a, b, b + n])
        faces.append(np.c_[a, b + n, a + n])
    return verts, np.vstack(faces)


def tube(cx, cy, d_out, d_in, z0, z1, frame=FLAT):
    rings = [circle(cx, cy, d_out)] + ([circle(cx, cy, d_in)] if d_in else [])
    return extrude(rings, z0, z1, frame)


class Part:
    def __init__(self, name):
        self.name, self.shells = name, []

    def add(self, shell):
        self.shells.append(shell)

    def triangles(self):
        return np.vstack([v[f] for v, f in self.shells])

    def write_stl(self, path):
        tris = self.triangles().astype(np.float32)
        nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-20
        with open(path, "wb") as f:
            f.write(f"Melon Pedal {self.name}".encode().ljust(80, b" "))
            f.write(struct.pack("<I", len(tris)))
            rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            rec["n"], rec["v"] = nrm, tris
            f.write(rec.tobytes())
        return len(tris)


# ============================================================ lid
def outline():
    return rrect(0, 0, W, L, R_CORNER)


def lid_outline():
    o = outline()
    return np.c_[o[:, 0], o[:, 1] / C]


def screw_axis(x, y, d):
    """3D point on the axis of the lid screw at (x, y), depth d (d = 0 top surface)."""
    a, b = lid2d(x, y)
    return LID.to3d(np.array([[a, b]]), d)[0]


def lid():
    part = Part("lid")
    P = lambda x, y: lid2d(x, y)
    through = [circle(*P(x, y), ENC_HOLE) for x, y in KNOBS]
    through += [circle(*P(*xy), FOOT_HOLE) for xy in FOOT_XYS] + [circle(*P(*xy), LED_HOLE) for xy in LED_XYS]
    esp = SCREEN == "esp32"
    bezel = rrect(*P(*LCD_C), *LCD_BEZEL, ESP_GLASS_R + ESP_CLEAR if esp else 2.5)
    view = esp_opening() if esp else rrect(*P(*LCD_C), *LCD_VIEW, 1.0)
    heads = [circle(*P(x, y), LID_SCREW_HEAD[0]) for x, y in LID_SCREWS]
    shanks = [circle(*P(x, y), LID_SCREW_HOLE) for x, y in LID_SCREWS]
    numbers = []
    for i, (x, y) in enumerate(KNOBS):
        numbers += text_rings(str(i + 1), *P(x + math.copysign(KNOB_NUMBER_DX, x), y + KNOB_NUMBER_DY), 4.0)
    pockets = [rrect(*P(x, y), ENC_POCKET, ENC_POCKET, 1.5) for x, y in KNOBS]
    pockets += [circle(*P(*xy), FOOT_HOLE) for xy in FOOT_XYS] + [circle(*P(*xy), LED_HOLE) for xy in LED_XYS]
    pockets += [view if esp else rrect(*P(*LCD_C), *LCD_POCKET, 1.0)]
    mx, my = LCD_C[0] + LCD_MOUNT_OFFSET[0], LCD_C[1] + LCD_MOUNT_OFFSET[1]
    standoffs = [circle(*P(mx + sx * LCD_MOUNT_HOLES[0] / 2, my + sy * LCD_MOUNT_HOLES[1] / 2), LCD_MOUNT_HOLE)
                 for sx in (-1, 1) for sy in (-1, 1)]     # through holes for the LCD standoffs
    if esp:
        standoffs = []                                    # held from below by the clamp bars, nothing shows on top
    through += standoffs
    pockets += standoffs

    o = lid_outline()
    e = EPS / 2
    h = LID_SCREW_HEAD[1]
    layers = [  # (depth range below the top, holes)
        ((0.0, ENGRAVE), [bezel] + through + heads + numbers),
        ((ENGRAVE - e, LCD_BEZEL_DEPTH), [bezel] + through + heads),
        ((LCD_BEZEL_DEPTH - e, h), [view] + through + heads),
        ((h - e, ENC_LID_T), [view] + through + shanks),
        ((ENC_LID_T - e, LID_T), pockets + shanks),
    ]
    for (t0, t1), holes in layers:
        part.add(extrude([o] + holes, -t1, -t0, LID, vertical_edges=True))
    if esp:
        rim = rrect(*P(*LCD_C), *ESP_COLLAR[:2], 4.0)
        part.add(extrude([rim, view], -LID_T - ESP_COLLAR[2], -LID_T + EPS, LID))
    return part


def esp_opening():
    """Hole behind the 3.5" glass: a rounded rectangle with a wider middle part (lid sketch coordinates)."""
    cx, cy = lid2d(*LCD_C)
    o = rrect(0, 0, *ESP_OPENING, 2.0)
    nx, ny, ox = ESP_NOTCH[0] / 2, ESP_NOTCH[1] / 2, ESP_OPENING[0] / 2
    k = len(o) // 4               # points per corner, in the order back right, back left, front left, front right
    left = [(-ox, ny), (-nx, ny), (-nx, -ny), (-ox, -ny)]
    right = [(ox, -ny), (nx, -ny), (nx, ny), (ox, ny)]
    return np.vstack([o[:2 * k], left, o[2 * k:], right]) + (cx, cy)


def clamp_bar(cx, cy, d, frame):
    """Shells of one clamp bar; d = height of its outer face along the frame normal."""
    w, n, t = ESP_BAR
    holes = [(cx, cy + sy * ESP_STANDOFFS[1] / 2) for sy in (-1, 1)]
    body, top = rrect(cx, cy, w, n, 2.0), d + t + ESP_DEPTH - LID_T
    yield extrude([body] + [circle(*h, ESP_BAR_HEAD[0]) for h in holes], d, d + ESP_BAR_HEAD[1], frame)
    yield extrude([body] + [circle(*h, ESP_BAR_HOLE) for h in holes], d + ESP_BAR_HEAD[1] - EPS / 2, d + t, frame)
    for sy in (-1, 1):
        yield extrude([rrect(cx, cy + sy * (n - ESP_BAR_FOOT) / 2, w, ESP_BAR_FOOT, 1.9)], d + t - EPS, top, frame)


def clamps(assembled=False):
    """The two clamp bars, side by side as printed (feet up), or in place under the lid for the previews."""
    part = Part("screen clamp")
    for sx in (-1, 1):
        if assembled:
            a, b = lid2d(*LCD_C)
            shells = clamp_bar(a + sx * ESP_STANDOFFS[0] / 2, b, -ESP_DEPTH - ESP_BAR[2], LID)
        else:
            shells = clamp_bar(sx * 8.0, 0.0, 0.0, FLAT)
        for sh in shells:
            part.add(sh)
    return part


def screen_dummy():
    """Simplified screen board in its place, for the previews and the fit check."""
    part = Part("screen")
    a, b = lid2d(*LCD_C)
    part.add(extrude([rrect(a, b, *ESP_GLASS[:2], ESP_GLASS_R)], -ESP_GLASS[2], 0, LID))
    part.add(extrude([rrect(a, b, 80.0, 53.0, 1.0)], -ESP_PCB_DEPTH + 1.6, -ESP_GLASS[2], LID))
    part.add(extrude([rrect(a, b, *ESP_PCB, 1.5)], -ESP_PCB_DEPTH, -ESP_PCB_DEPTH + 1.6, LID))
    off, n, w, depth = ESP_HEADER
    part.add(extrude([rrect(a, b + off, n, w, 0.3)], -depth, -ESP_PCB_DEPTH, LID))
    for sx in (-1, 1):
        for sy in (-1, 1):
            part.add(tube(a + sx * ESP_STANDOFFS[0] / 2, b + sy * ESP_STANDOFFS[1] / 2, 4.0, 1.8,
                          -ESP_DEPTH, -ESP_PCB_DEPTH, LID))
    return part


# ============================================================ tray
def tray():
    part = Part("tray")
    # floor with vents
    vents = [rrect(x, sum(FLOOR_VENT_Y) / 2, VENT_W, FLOOR_VENT_Y[1] - FLOOR_VENT_Y[0], VENT_W / 2)
             for x in FLOOR_VENTS_X]
    part.add(extrude([outline()] + vents, 0, FLOOR))

    # back wall (normal +y). Sketch coords: a = -x (right as seen from behind), b = z
    back = Frame((0, 1, 0))
    span = HW - R_CORNER + EPS
    wall_rect = rect(-span, 0, span, TOPFLAG)
    jack_holes = [circle(-x, JACK_Z, d) for x, d, _, _ in JACKS]
    labels = []
    for x, _, _, txt in JACKS:
        labels += text_rings(txt, -x, LABEL_Z, 2.8 if txt == "USB-C" else LABEL_CAP)   # narrow gap to the next label
    labels += text_rings(MIDI_LABEL[0], -MIDI_LABEL[1], MIDI_LABEL[2], LABEL_CAP)
    part.add(extrude([wall_rect] + jack_holes + labels, HL - ENGRAVE, HL, back, to_top=True))
    part.add(extrude([wall_rect] + jack_holes, HL - JACK_WALL_T, HL - ENGRAVE + EPS / 2, back, to_top=True))
    jack_pockets = [circle(-x, JACK_Z, p) for x, _, p, _ in JACKS]
    part.add(extrude([wall_rect] + jack_pockets, HL - WALL, HL - JACK_WALL_T + EPS / 2, back, to_top=True))

    # front wall (normal -y)
    part.add(extrude([wall_rect], HL - WALL, HL, Frame((0, -1, 0)), to_top=True))

    # right wall (normal +x): a = y. USB cut-out, HDMI opening.
    span_y = HL - R_CORNER + EPS
    side_rect = rect(-span_y, 0, span_y, TOPFLAG)
    (y0, y1), (z0, z1) = USB_CUT_Y, USB_CUT_Z
    usb = rrect((y0 + y1) / 2, (z0 + z1) / 2, y1 - y0, z1 - z0, USB_CUT_R)
    right = Frame((1, 0, 0))
    if HDMI:
        hy, hz = HDMI
        s0, s1, sh = HDMI_SLOT
        holes = [usb, rrect(hy, hz, *HDMI_HOLE, 1.0)]
        holes += [rrect(hy + k * (s0 + s1) / 2, hz, s1 - s0, sh, sh / 2) for k in (-1, 1)]
        label = text_rings("HDMI", hy, HDMI_LABEL_Z, LABEL_CAP)
        part.add(extrude([side_rect] + holes + label, HW - ENGRAVE, HW, right, to_top=True))
        part.add(extrude([side_rect] + holes, HW - HDMI_WALL_T, HW - ENGRAVE + EPS / 2, right, to_top=True))
        part.add(extrude([side_rect, usb, rrect(hy, hz, *HDMI_POCKET, 1.0)], HW - WALL, HW - HDMI_WALL_T + EPS / 2,
                         right, to_top=True))
    else:
        part.add(extrude([side_rect, usb], HW - WALL, HW, right, to_top=True))

    # left wall (normal -x): a = -y. Vent slots.
    vents = [rrect(-y, sum(VENT_Z) / 2, VENT_W, VENT_Z[1] - VENT_Z[0], VENT_W / 2) for y in VENT_YS]
    part.add(extrude([side_rect] + vents, HW - WALL, HW, Frame((-1, 0, 0)), to_top=True))

    # rounded corners
    for sx, sy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        cx, cy = sx * (HW - R_CORNER), sy * (HL - R_CORNER)
        part.add(extrude([arc_band(cx, cy, R_CORNER - WALL, R_CORNER, a0 - 2, a0 + 92)], 0, TOPFLAG, to_top=True))

    # lid screw bosses: tilted tube with the insert hole, on a vertical column
    for x, y in LID_SCREWS:
        a, b = lid2d(x, y)
        d_hole = -LID_T - INSERT_DEPTH
        part.add(tube(a, b, BOSS_D, INSERT_HOLE, d_hole, -LID_T, LID))
        part.add(tube(a, b, BOSS_D, None, d_hole - BOSS_CAP + EPS, d_hole + EPS, LID))
        cx, cy, cz = screw_axis(x, y, d_hole - BOSS_CAP / 2 + EPS / 2)
        part.add(tube(cx, cy, BOSS_D, None, FLOOR - EPS, cz))

    # Pi 4 and I/O board standoffs
    for hx, hy in PI_HOLES:
        part.add(tube(PI_X0 + hx, PI_Y0 + hy, STANDOFF_D, PI_PILOT, FLOOR - EPS, FLOOR + PI_STANDOFF))
    for x, y in io_holes():
        part.add(tube(x, y, STANDOFF_D, IO_BOARD["pilot"], FLOOR - EPS, FLOOR + IO_BOARD["standoff"]))
    for x in IO_BOARD.get("posts_x", ()):
        part.add(tube(x, IO_BOARD["y"][1] - 6.0, STANDOFF_D, None, FLOOR - EPS, FLOOR + IO_BOARD["standoff"]))
    return part


def io_holes():
    (x0, x1), (y0, y1), k = IO_BOARD["x"], IO_BOARD["y"], IO_BOARD["hole_inset"]
    front = [(x0 + k, y0 + k), (x1 - k, y0 + k)]
    if "posts_x" in IO_BOARD:     # the 6.35 jacks cover the back corners; their nuts hold that edge
        return front
    return front + [(x0 + k, y1 - k), (x1 - k, y1 - k)]


# ========================================================= checks
def check_closed(part):
    """Every edge of every shell is used exactly twice, in opposite directions."""
    for i, (v, f) in enumerate(part.shells):
        e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        fwd = {tuple(x) for x in e}
        if len(fwd) != len(e) or any((b, a) not in fwd for a, b in fwd):
            raise RuntimeError(f"{part.name}: shell {i} is not closed")
        tri = v[f]
        vol = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6
        if vol <= 0:
            raise RuntimeError(f"{part.name}: shell {i} is inside out")


def lid_part_box(name):
    """Corners (8, 3) of a lid-mounted part's envelope in world coordinates."""
    x, y, sa, sb, depth = LID_PARTS[name]
    a, b = lid2d(x, y)
    pts = [(a + i * sa / 2, b + j * sb / 2) for i in (-1, 1) for j in (-1, 1)]
    p2 = np.array(pts)
    return np.vstack([LID.to3d(p2, -LID_T), LID.to3d(p2, -LID_T - depth)])


def clearance_report():
    """Smallest vertical gap between each lid part and the floor parts below it."""
    lines = []
    for name, (x, y, sa, sb, depth) in LID_PARTS.items():
        a, b = lid2d(x, y)
        ga, gb = np.meshgrid(np.linspace(a - sa / 2, a + sa / 2, 15), np.linspace(b - sb / 2, b + sb / 2, 15))
        bottom = LID.to3d(np.c_[ga.ravel(), gb.ravel()], -LID_T - depth)
        best = (1e9, "floor")
        for fname, (x0, x1, y0, y1, z0, z1) in FLOOR_PARTS.items():
            m = (bottom[:, 0] > x0) & (bottom[:, 0] < x1) & (bottom[:, 1] > y0) & (bottom[:, 1] < y1)
            if m.any():
                gap = (bottom[m, 2] - z1).min()
                if gap < best[0]:
                    best = (gap, fname)
        if best[1] == "floor":
            best = ((bottom[:, 2] - FLOOR).min(), "floor")
        lines.append((name, best[0], best[1]))
    return lines


def stack_limit():
    """Highest point (above the underside of the Pi's board) that stays 2 mm below everything under the lid."""
    x0, x1, y0, y1, z0, _ = FLOOR_PARTS["Pi 4 board"]
    low = (1e9, "")
    for name, (x, y, sa, sb, depth) in LID_PARTS.items():
        a, b = lid2d(x, y)
        ga, gb = np.meshgrid(np.linspace(a - sa / 2, a + sa / 2, 41), np.linspace(b - sb / 2, b + sb / 2, 41))
        q = LID.to3d(np.c_[ga.ravel(), gb.ravel()], -LID_T - depth)
        m = (q[:, 0] > x0) & (q[:, 0] < x1) & (q[:, 1] > y0) & (q[:, 1] < y1)
        if m.any():
            low = min(low, (q[m, 2].min() - z0 - 2.0, name))
    return low


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--preview", action="store_true", help="also write preview PNGs")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--footswitches", type=int, choices=(1, 2), default=None,
                    help="1 = centred (default), 2 = side by side (default with --screen esp32); "
                         "the 2-switch lid is written as melon-pedal-lid-2fs.stl")
    ap.add_argument("--screen", choices=("ili9341", "esp32"), default="ili9341",
                    help='ili9341 = 2.8" screen (default), esp32 = 3.5" Waveshare touch board: own lid, tray and '
                         "clamp bars, written as *-esp32.stl")
    ap.add_argument("--foot-spacing", type=float, default=FOOT_SPACING,
                    help=f"centre-to-centre distance with 2 footswitches (default {FOOT_SPACING:.0f} mm)")
    args = ap.parse_args()
    sys.modules["make_enclosure"] = sys.modules[__name__]   # enclosure_preview must see the settings made here
    esp = args.screen == "esp32"
    set_screen(args.screen)
    set_footswitches(args.footswitches or (2 if esp else 1), args.foot_spacing)
    if esp:
        suffix = "-esp32" if FOOTSWITCHES == 2 else "-esp32-1fs"
    else:
        suffix = "" if FOOTSWITCHES == 1 else "-2fs"
    os.makedirs(args.out, exist_ok=True)
    print(f"label font: {FONT.get_file()}")
    print(f"slope: {math.degrees(ALPHA):.1f} deg, {H_FRONT:.0f} -> {H_BACK:.0f} mm")
    if FOOTSWITCHES == 2:
        print(f"footswitches: 2, {FOOT_SPACING:.0f} mm apart at x = {FOOT_XYS[0][0]:+.0f} / {FOOT_XYS[1][0]:+.0f}")
    parts = [(tray(), f"melon-pedal-tray{'-esp32' if esp else ''}.stl"), (lid(), f"melon-pedal-lid{suffix}.stl")]
    if esp:
        parts.append((clamps(), "melon-pedal-screen-clamps-esp32.stl"))
    for part, fname in parts:
        check_closed(part)
        n = part.write_stl(os.path.join(args.out, fname))
        print(f"{fname}: {len(part.shells)} shells, {n} triangles")
    print("clearance (lid part -> nearest part below):")
    for name, gap, below in clearance_report():
        flag = "  <-- TOO CLOSE" if gap < 2.0 else ""
        print(f"  {name:21s} {gap:5.1f} mm above {below}{flag}")
    limit, name = stack_limit()
    print(f"room for the Pi stack: {limit:.1f} mm from the underside of the Pi board (2 mm below the {name})")
    if args.preview:
        from enclosure_preview import write_previews
        write_previews([p for p, _ in parts[:2]], args.out, suffix, [clamps(True), screen_dummy()] if esp else [])


if __name__ == "__main__":
    main()
