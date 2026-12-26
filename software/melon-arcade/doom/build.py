#!/usr/bin/env python3
"""Makes Meloom.wad, the Melon version of Freedoom: Freedoom's levels, monsters and music with Melon pictures.

    python3 build.py freedoom1.wad Meloom.wad [--phase "PHASE 1"]

Freedoom's own file is only read. What changes: title, logo, menus, help and credits, status bar with the melon
hero's face, health pick-ups (melon slices), barrels (watermelons that burst), the flying trilobite (a flying
melon that spits seeds), crates and company signs. See README.md; pictures in art.py, file format in wad.py.
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFont

import art
import wad as wadfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"

STRINGS = """
# --- Meloom (the Melon version of Freedoom) ---
[STRINGS]
GOTHTHBONUS = Melon slice!
GOTSTIM = Half a melon. Juicy!
GOTMEDINEED = A big melon, just in time!
GOTMEDIKIT = A big, cold melon.
GOTSUPER = The Golden Melon!
"""


def fonts(folder=None):
    """Fredoka and Barlow from melon-display, or DejaVu."""
    for d in (folder, os.environ.get("MELON_FONTS"), "/opt/melon-display/melon_display/fonts",
              os.path.join(HERE, "..", "..", "melon-display", "melon_display", "fonts")):
        if d and os.path.exists(os.path.join(d, "Fredoka-Variable.ttf")):
            break
    else:
        d = None

    def load(name, size, weight=None):
        if d is None:
            try:
                return ImageFont.truetype(DEJAVU, int(size * 0.85))
            except OSError:
                return ImageFont.load_default(size)
        f = ImageFont.truetype(os.path.join(d, name), size)
        if weight:
            try:
                f.set_variation_by_axes([weight if b"eight" in (a["name"] if isinstance(a["name"], bytes) else
                                                              a["name"].encode()) else a["default"]
                                         for a in f.get_variation_axes()])
            except (OSError, AttributeError, NotImplementedError):
                pass
        return f
    return {"logo": lambda s: load("Fredoka-Variable.ttf", s, 700), "head": load("Fredoka-Variable.ttf", 20, 600),
            "sign": load("Fredoka-Variable.ttf", 20, 700), "body": load("BarlowSemiCondensed-SemiBold.ttf", 13),
            "bold": load("BarlowSemiCondensed-Bold.ttf", 13), "small": load("BarlowSemiCondensed-SemiBold.ttf", 11)}


class Mod:
    def __init__(self, wad, font_dir=None):
        self.wad = wad
        self.pal = wadfile.Palette(wad.get("PLAYPAL"))
        self.fonts = fonts(font_dir)

    def picture(self, name):
        return wadfile.decode(self.wad.get(name), self.pal)

    def put(self, name, img, offset=None):
        """Replace a picture. offset None: the same place as the old one (centre and bottom stay)."""
        if not self.wad.has(name):                       # another Freedoom version: leave out what it doesn't have
            print(f"  (no {name} in this Freedoom)")
            return
        if offset is None:
            w, h, left, top = wadfile.size(self.wad.get(name))
            offset = (left + (img.width - w) // 2, top + img.height - h)
        self.wad.replace(name, wadfile.encode(img, self.pal, offset))

    def change(self, name, fn):
        if self.wad.has(name):
            self.put(name, fn(self.picture(name)))

    # ---------------------------------------------------------------- screens
    def screens(self, phase):
        f = self.fonts
        self.put("TITLEPIC", art.title(f, phase, "MELON PEDAL"))
        # Doom draws the menu's logo at (94, 2) minus its offset
        self.put("M_DOOM", art.logo(*art.LOGO, f["logo"]), (94 - art.LOGO_AT[0], 2 - art.LOGO_AT[1]))
        help_ = art.page(f, "Controls", [
            ("KNOBS",),
            ("1 turn / 2 turn", "look around / walk"),
            ("3 turn / 4 turn", "sidestep / change weapon"),
            ("4 push / 2 push", "open doors, OK / game menu"),
            ("footswitch", "fire (hold: keep firing)"),
            ("CONTROLLER",),
            ("sticks / D-pad", "walk and look / walk and turn"),
            ("RT or X / LT or B", "fire / run"),
            ("A / LB RB / Y", "open doors, OK / weapon / map"),
        ], "Push knob 1: back to the pedal, game saved", x2=122)
        for name in ("HELP1", "HELP2"):
            if not self.wad.has(name):                   # phase 2 has neither; the patched menu shows HELP2
                self.wad.add(name, b"")
            self.put(name, help_, (0, 0))
        self.put("CREDIT", art.page(f, "Credits", [
            ("Meloom is Freedoom with Melon pictures.",),
            ("Freedoom", "© 2001-2024, its contributors:"),
            ("", "levels, monsters, sounds, music"),
            ("", "freedoom.github.io"),
            ("Engine", "PrBoom (libretro), GNU GPL"),
            ("Melon art", "Melon Pedal"),
            ("Freedoom's licence and names are on the pedal:",),
            ("/opt/melon-arcade/doom/freedoom",),
        ], x2=84, step=16, top=54))
        self.put("INTERPIC", art.tiles())
        green = [(0, (26, 70, 38)), (60, (110, 190, 90)), (130, (206, 240, 150)), (255, (255, 255, 236))]
        bars = ("M_THERM", "M_LS", "M_PAL", "M_COLORS")         # sliders and boxes, made of parts that must fit
        titles = ("M_NEWG", "M_SKILL", "M_EPISOD", "M_OPTTTL", "M_SVOL")      # these stand on the title page's logo
        for name in set(self.wad.names("M_")) - {"M_DOOM"}:
            data = self.wad.get(name)
            if name.startswith("M_SKULL"):
                self.put(name, self.cursor(name))
            elif len(data) > 8 and 0 < wadfile.size(data)[0] <= 320 and 0 < wadfile.size(data)[1] <= 200:
                self.change(name, lambda im: art.ramp(im, green))
                if not name.startswith(bars):
                    pad = 6 if name in titles else 2
                    w, h, left, top = wadfile.size(self.wad.get(name))
                    self.put(name, art.lifted(self.picture(name), pad, plate=name in titles), (left + pad, top + pad))

    def cursor(self, name):
        w, h = wadfile.size(self.wad.get(name))[:2]
        im = Image.new("RGBA", (w, h))
        s = art.half(w, max(6, w // 2 + 1), seeds=3).rotate(-14 if name.endswith("1") else 14, expand=True)
        s = s.resize((w, min(h, round(s.height * w / s.width))), Image.LANCZOS)
        im.alpha_composite(s, (0, (h - s.height) // 2))
        return im

    # ---------------------------------------------------------------- status bar
    def status_bar(self):
        green = [(0, (4, 10, 6)), (55, (22, 52, 32)), (110, (70, 130, 78)), (170, (160, 214, 128)), (255, (243, 250, 220))]
        for name in ("STBAR", "STARMS", *[f"STFB{i}" for i in range(4)]):
            self.change(name, lambda im: art.ramp(im, green))
        pink = [(0, art.INK), (60, (92, 14, 30)), (170, art.FLESH), (255, (255, 214, 210))]
        for name in self.wad.names("STTNUM") + ["STTPRCNT", "STTMINUS"]:
            self.change(name, lambda im: art.ramp(im, pink))

        def face(name, **kw):
            if self.wad.has(name):
                self.put(name, art.stem(art.ball(27, 27, seed=2, **kw), up=3), (-3, -1))
        for p in range(5):
            for i, look in enumerate((-1.0, 0.0, 1.0)):
                face(f"STFST{p}{i}", mood="calm" if p < 3 else "pain" if i == 1 and p == 4 else "ouch", look=look,
                     yaw=look * 9, hurt=p)
            face(f"STFTL{p}0", mood="angry", mouth=0.3, yaw=38, hurt=p)
            face(f"STFTR{p}0", mood="angry", mouth=0.3, yaw=-38, hurt=p)
            face(f"STFOUCH{p}", mood="ouch", hurt=p)
            face(f"STFEVL{p}", mood="grin", mouth=0.5, hurt=p)
            face(f"STFKILL{p}", mood="angry", mouth=0.55, hurt=p)
        face("STFGOD0", mood="grin", mouth=0.5, gold=True)
        face("STFDEAD0", mood="dead", hurt=4, cracks=0.4)

    # ---------------------------------------------------------------- things in the levels
    def things(self):
        for name in ("BON1A0", "BON1B0", "BON1C0", "BON1D0"):
            tilt = {"A": 0, "B": 5, "C": 0, "D": -5}[name[4]]
            self.put(name, art.outlined(art.wedge(15, 17).rotate(tilt, resample=Image.BICUBIC)))
        self.put("STIMA0", art.outlined(art.half(24, 12, seeds=4)))
        self.put("MEDIA0", art.outlined(art.half(40, 21, seeds=6, cross=True)))
        for i, name in enumerate(("SOULA0", "SOULB0", "SOULC0", "SOULD0")):
            self.put(name, art.stem(art.ball(27, 27, mood="grin", mouth=0.4, gold=True, yaw=(-14, 0, 14, 0)[i]), up=3))
        # barrels: standing watermelons with a fuse
        for i, name in enumerate(("BAR1A0", "BAR1B0")):
            self.put(name, self.fuse(art.ball(27, 31, seed=3), lit=i))
        self.put("BEXPA0", self.fuse(art.ball(28, 31, seed=3, cracks=0.25, glow=True), lit=1))
        self.put("BEXPB0", art.ball(32, 33, seed=3, cracks=1.0, glow=True))
        self.put("BEXPC0", art.splash(46, 46, 0.1))
        self.put("BEXPD0", art.splash(60, 54, 0.45))
        self.put("BEXPE0", art.splash(64, 56, 0.95))

    @staticmethod
    def fuse(img, lit):
        out = art.stem(img, up=5)
        d = ImageDraw.Draw(out)
        x = min(out.width - 2, out.width // 2 + 4)
        d.rectangle([x - 1, 0, x + lit, 1 + lit], fill=(255, 236, 150, 255) if lit else (255, 150, 60, 255))
        return out

    def flying_melon(self):
        """The trilobite's sprites: seen from 8 sides, attack, pain and death."""
        w, h = 62, 58
        poses = {"A": dict(mood="angry", mouth=0.15), "B": dict(mood="angry", mouth=0.45), "C": dict(mood="angry", mouth=0.8),
                 "D": dict(mood="angry", mouth=1.0, glow=True), "E": dict(mood="pain", cracks=0.15),
                 "F": dict(mood="ouch", cracks=0.15)}
        views = {"1": 0, "2": -45, "3": -90, "4": -135, "5": 180}
        for name in self.wad.names("HEAD"):
            frame = name[4:5]
            if frame in poses:
                yaw = views.get(name[5:6])
                if yaw is not None:
                    self.put(name, art.stem(art.ball(w, h, yaw=yaw, seed=2, **poses[frame]), up=7))
        self.put("HEADG0", art.stem(art.ball(w, h, mood="dead", cracks=0.6, seed=2), up=7))
        self.put("HEADH0", art.ball(w + 6, h, mood="dead", cracks=1.0, seed=4))
        self.put("HEADI0", art.splash(80, 72, 0.25, seed=8))
        self.put("HEADJ0", art.splash(80, 66, 0.6, seed=8))
        self.put("HEADK0", art.splash(80, 48, 0.95, seed=8))
        self.put("HEADL0", art.remains(82, 30))
        self.put("BAL2A0", art.seed_shot(15, 15))
        self.put("BAL2B0", art.seed_shot(17, 17, big=True))

    # ---------------------------------------------------------------- walls
    def walls(self):
        slice_ = art.outlined(art.half(40, 20, seeds=5), (60, 40, 20))
        for l, r in (("BCRATEL1", "BCRATER1"), ("GCRATEL1", "GCRATER1")):       # crates of melons (left + right half)
            if not (self.wad.has(l) and self.wad.has(r)):
                continue
            a, b = self.picture(l), self.picture(r)
            both = Image.new("RGBA", (a.width + b.width, max(a.height, b.height)))
            both.paste(a, (0, 0))
            both.paste(b, (a.width, 0))
            both.alpha_composite(slice_, ((both.width - 40) // 2, 34))
            self.put(l, both.crop((0, 0, a.width, a.height)))
            self.put(r, both.crop((a.width, 0, both.width, b.height)))
        if self.wad.has("CYL1_1") and self.wad.has("W13_1"):                     # the big company sign on steel
            w, h = wadfile.size(self.wad.get("CYL1_1"))[:2]
            steel = self.picture("W13_1")
            im = Image.new("RGBA", (w, h))
            for x in range(0, w, steel.width):
                im.paste(steel, (x, 0))
            im.alpha_composite(art.outlined(art.half(66, 33, seeds=6)), ((w - 66) // 2, 6))
            art.text(im, (w // 2, 62), "MELON", self.fonts["sign"], art.RIND, "ms", shadow=False)
            self.put("CYL1_1", im)
        if self.wad.has("DOOR2_1"):                                              # and the one on the big doors
            im = self.picture("DOOR2_1")
            ImageDraw.Draw(im).rectangle([15, 25, 80, 62], fill=art.SURFACE + (255,))
            im.alpha_composite(art.half(40, 20, seeds=5), (28, 27))
            art.text(im, (48, 60), "MELON", self.fonts["bold"], art.LIME, "ms")
            self.put("DOOR2_1", im)

    def strings(self):
        if self.wad.has("DEHACKED"):
            self.wad.replace("DEHACKED", self.wad.get("DEHACKED").rstrip(b"\0") + b"\n" + STRINGS.encode("ascii"))

    def everything(self, phase):
        self.screens(phase)
        self.status_bar()
        self.things()
        self.flying_melon()
        self.walls()
        self.strings()
        self.wad.add("MELOOM", b"Freedoom with Melon pictures, made by the Melon Pedal's melon-arcade/doom/build.py\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("freedoom")
    ap.add_argument("out")
    ap.add_argument("--phase", default="PHASE 1", help="line under the logo on the title screen")
    ap.add_argument("--fonts", help="folder with Fredoka-Variable.ttf and BarlowSemiCondensed-*.ttf")
    args = ap.parse_args()
    with open(args.freedoom, "rb") as f:
        wad = wadfile.Wad(f.read())
    if not wad.has("FREEDOOM"):
        sys.exit("build.py: this is not Freedoom (its licence allows changes, others may not)")
    Mod(wad, args.fonts).everything(args.phase)
    with open(args.out + ".tmp", "wb") as f:
        f.write(wad.bytes())
    os.replace(args.out + ".tmp", args.out)
    print(f"  {os.path.basename(args.out)}: {os.path.getsize(args.out) // 1000000} MB")


if __name__ == "__main__":
    main()
