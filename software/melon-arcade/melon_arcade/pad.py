"""The game controller for the arcade (8BitDo Ultimate C dongle and other X-input pads), read straight from
/dev/input like the pedal's own gamepad.py (melon-pedald ignores the pad while the arcade runs).

Buttons map by position to the RetroPad (Nintendo layout): bottom = B, right = A, left = Y, top = X,
LB / RB = L / R, LT / RT = L2 / R2, Start, Select. The left stick also works as the D-pad, except in games that
read both sticks themselves (Doom: `buttons` and `analog`).
Home (or Select + Start together) opens the arcade menu.
"""
import os
import queue
import select
import struct
import threading
import time

from . import libretro as lr

EVENT = struct.Struct("llHHi")
EV_KEY, EV_ABS = 1, 3
# Linux button codes (xpad) -> RetroPad bit
BUTTONS = {304: lr.B, 305: lr.A, 307: lr.Y, 308: lr.X, 310: lr.L, 311: lr.R, 314: lr.SELECT, 315: lr.START,
           317: lr.L3, 318: lr.R3}
HOME = 316
DPAD_KEYS = {544: lr.UP, 545: lr.DOWN, 546: lr.LEFT, 547: lr.RIGHT}
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, HAT_X, HAT_Y = 0, 1, 2, 3, 4, 5, 16, 17
STICKS = {ABS_X: (0, 0), ABS_Y: (0, 1), ABS_RX: (1, 0), ABS_RY: (1, 1)}      # -> (stick, axis) as libretro counts them
# menus go by the labels on the controller (like the pedal's own gamepad.py): bottom A = choose, right B = back
LABELS = {304: "a", 305: "b", 307: "x", 308: "y", 310: "l", 311: "r", 314: "select", 315: "start"}
DIRS = {lr.UP: "up", lr.DOWN: "down", lr.LEFT: "left", lr.RIGHT: "right"}


def find_pads(proc="/proc/bus/input/devices"):
    try:
        with open(proc) as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return []
    bits = struct.calcsize("l") * 8
    out = []
    for b in blocks:
        name, handlers, keys = "", [], []
        for line in b.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].split()
            elif line.startswith("B: KEY="):
                keys = line.split("=", 1)[1].split()
        ev = next((h for h in handlers if h.startswith("event")), None)
        if not ev or not any(h.startswith("js") for h in handlers) or not keys:
            continue
        word, bit = divmod(304, bits)
        try:
            if int(keys[len(keys) - 1 - word], 16) >> bit & 1:
                out.append((f"/dev/input/{ev}", name))
        except (IndexError, ValueError):
            pass
    return out


class Pad:
    """bits: RetroPad buttons held now (for the game). events: ("press", label) / ("menu",) / ("pad", on) for menus."""

    def __init__(self, finder=find_pads):
        self.finder = finder
        self.bits = 0
        self.keys = 0             # from buttons
        self.hat = 0              # from the D-pad
        self.stick = 0            # from the left stick
        self.trig = 0
        self.sticks = [[0, 0], [0, 0]]       # left, right: x, y (-32768..32767)
        self.events = queue.Queue()
        self.name = None
        self.ranges = {}

    @property
    def buttons(self):
        """The buttons and D-pad held now, without the left stick."""
        return self.keys | self.hat | self.trig

    def analog(self, stick, axis):
        return self.sticks[stick][axis] if axis < 2 else 0

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="arcade-pad").start()

    def _run(self):
        while True:
            pads = self.finder()
            if not pads:
                time.sleep(1.0)
                continue
            path, name = pads[0]
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                time.sleep(3.0)
                continue
            self.name = name
            self.events.put(("pad", True))
            try:
                while True:
                    r, _, _ = select.select([fd], [], [], 0.5)
                    if not r:
                        continue
                    data = os.read(fd, EVENT.size * 64)
                    if not data:
                        break
                    for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                        _, _, typ, code, value = EVENT.unpack_from(data, i)
                        self.event(typ, code, value)
            except OSError:
                pass
            finally:
                os.close(fd)
                self.name = None
                self.keys = self.hat = self.stick = self.trig = 0
                self.sticks = [[0, 0], [0, 0]]
                self._update()
                self.events.put(("pad", False))

    def _update(self):
        old = self.bits
        self.bits = self.keys | self.hat | self.stick | self.trig
        pressed = self.bits & ~old
        for bit, name in DIRS.items():
            if pressed >> bit & 1:
                self.events.put(("press", name))
        both = (1 << lr.SELECT) | (1 << lr.START)
        if self.bits & both == both and old & both != both:
            self.events.put(("menu",))

    def event(self, typ, code, value):
        if typ == EV_KEY:
            if code == HOME:
                if value == 1:
                    self.events.put(("menu",))
                return
            if value == 1 and code in LABELS:
                self.events.put(("press", LABELS[code]))
            bit = BUTTONS.get(code, DPAD_KEYS.get(code))
            if bit is None:
                return
            if value:
                self.keys |= 1 << bit
            else:
                self.keys &= ~(1 << bit)
        elif typ == EV_ABS:
            if code in STICKS:
                stick, axis = STICKS[code]
                self.sticks[stick][axis] = value
            if code == HAT_X:
                self.hat = (self.hat & ~((1 << lr.LEFT) | (1 << lr.RIGHT))) | \
                    ((1 << lr.LEFT) if value < 0 else (1 << lr.RIGHT) if value > 0 else 0)
            elif code == HAT_Y:
                self.hat = (self.hat & ~((1 << lr.UP) | (1 << lr.DOWN))) | \
                    ((1 << lr.UP) if value < 0 else (1 << lr.DOWN) if value > 0 else 0)
            elif code in (ABS_X, ABS_Y):
                v = value / 32768.0                      # xpad sticks: -32768..32767
                lo, hi = (lr.LEFT, lr.RIGHT) if code == ABS_X else (lr.UP, lr.DOWN)
                self.stick = (self.stick & ~((1 << lo) | (1 << hi))) | \
                    ((1 << lo) if v < -0.5 else (1 << hi) if v > 0.5 else 0)
            elif code in (ABS_Z, ABS_RZ):                # triggers: 0..255 (xpad)
                bit = lr.L2 if code == ABS_Z else lr.R2
                self.trig = (self.trig & ~(1 << bit)) | ((1 << bit) if value > 128 else 0)
            else:
                return
        else:
            return
        self._update()
