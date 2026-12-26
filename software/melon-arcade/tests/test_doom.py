"""Doom in Melon Arcade: the pedal's knobs and footswitch as a controller, both sticks, the 4:3 picture, the link
to melon-pedald, and the Melon version of Freedoom made from a tiny made-up WAD. No real core or Freedoom needed.

Run from software/melon-arcade:   python3 -m unittest discover -s tests -v
"""
import json
import os
import socket
import struct
import sys
import tempfile
import time
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "doom"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "melon-display"))

import build                                                                      # noqa: E402
import wad as wadfile                                                             # noqa: E402
from PIL import Image                                                             # noqa: E402
from melon_arcade import controls, frame, library, libretro as lr, pad           # noqa: E402


class KnobsTest(unittest.TestCase):
    def setUp(self):
        self.k = controls.Knobs()

    def frames(self, n):
        for _ in range(n):
            self.k.frame()

    def test_turning_looks_and_stops(self):
        self.k.turn(0, 1)
        self.assertEqual(self.k.analog(1, 0), controls.FULL)
        self.k.turn(0, -1)                                        # the other way: at once, not after the rest
        self.assertEqual(self.k.analog(1, 0), -controls.FULL)
        self.frames(controls.TURN_FRAMES)
        self.assertEqual(self.k.analog(1, 0), 0)
        self.k.turn(0, 50, 4)
        self.frames(controls.TURN_MAX)
        self.assertEqual(self.k.analog(1, 0), 0)

    def test_every_walk_click_counts_in_a_menu(self):
        up = 1 << lr.UP
        self.k.turn(1, 1)
        self.assertTrue(self.k.bits() & up)
        self.frames(3)
        self.k.turn(1, 1)                                         # up for one frame, then down again
        self.assertFalse(self.k.bits() & up)
        self.frames(1)
        self.assertTrue(self.k.bits() & up)
        self.k.turn(1, -1)                                        # backwards replaces forwards
        self.assertEqual(self.k.bits(), 1 << lr.DOWN)
        self.frames(controls.WALK_FRAMES)
        self.assertEqual(self.k.bits(), 0)

    def test_footswitch_fires_while_held_and_a_tap_is_seen(self):
        fire = 1 << lr.R2
        self.k.foot(1, True)
        self.frames(100)
        self.assertEqual(self.k.bits(), fire)
        self.k.foot(1, False)
        self.assertEqual(self.k.bits(), 0)
        self.k.foot(1, True)
        self.k.foot(1, False)                                     # shorter than a frame
        self.assertEqual(self.k.bits(), fire)
        self.k.release()
        self.assertEqual(self.k.bits(), 0)


class PadTest(unittest.TestCase):
    def test_both_sticks(self):
        p = pad.Pad(finder=lambda: [])
        p.event(3, 0, -32768)                                     # left stick left, right stick right
        p.event(3, 3, 20000)
        p.event(1, 304, 1)
        self.assertEqual((p.analog(0, 0), p.analog(1, 0), p.analog(1, 1)), (-32768, 20000, 0))
        self.assertEqual(p.buttons, 1 << lr.B)                    # Doom: the stick is not also the D-pad
        self.assertEqual(p.bits, 1 << lr.B | 1 << lr.LEFT)        # the other games: it is


class PictureTest(unittest.TestCase):
    def test_fills_the_screen(self):
        path = os.path.join(tempfile.mkdtemp(), "fb")
        out = frame.FrameOut(path)
        px = np.repeat(np.arange(200, dtype=np.uint16)[:, None], 320, 1)
        out.show_tall(px, 320, 200)
        self.assertEqual((out.last.shape, out.last[0, 0], out.last[239, 0]), ((240, 320), 0, 199))
        out.close()


class ArcadeKnobsTest(unittest.TestCase):
    """What melon-pedald sends arrives where it should: launcher, game with pedal controls, other games."""

    def setUp(self):
        import melon_arcade
        from melon_arcade.__main__ import Arcade
        ours, theirs = socket.socketpair()
        tmp = tempfile.mkdtemp()
        real, melon_arcade.sound_or_none = melon_arcade.sound_or_none, lambda *a: None
        start, pad.Pad.start = pad.Pad.start, lambda self: None
        try:
            self.app = Arcade(type("A", (), {"theme": "watermelon", "roms": tmp, "data": tmp, "playback": "",
                                             "fb": os.path.join(tmp, "fb"), "link": theirs.detach()})())
        finally:
            melon_arcade.sound_or_none, pad.Pad.start = real, start
        self.sock = ours
        self.addCleanup(ours.close)

    def send(self, **m):
        self.sock.sendall((json.dumps(m) + "\n").encode())

    def event(self):
        return self.app.pad.events.get(timeout=2)

    def test_launcher(self):
        self.send(turn=0, d=1, a=1)
        self.send(turn=1, d=-1, a=1)
        self.send(press=3, down=True)
        self.send(press=2, down=True)
        self.assertEqual([self.event() for _ in range(4)], [("press", "down"), ("press", "left"), ("press", "a"), ("menu",)])

    def test_in_a_game(self):
        self.app.playing = library.BY_ID["nes"]
        self.send(foot=1, down=True)
        self.send(turn=1, d=1, a=1)
        self.send(press=2, down=True)                             # knob 3 opens the menu in every game
        self.assertEqual(self.event(), ("menu",))
        self.assertEqual(self.app.knobs.bits(), 0)
        self.app.playing = library.BY_ID["doom"]
        self.send(foot=1, down=True)
        for _ in range(100):
            if self.app.knobs.bits():
                break
            time.sleep(0.01)
        self.assertEqual(self.app.knobs.bits(), 1 << lr.R2)

    def test_tells_the_pedal(self):
        self.app.link.send(mute=True, foot=True)
        self.assertEqual(json.loads(self.sock.recv(200)), {"mute": True, "foot": True})


class WadTest(unittest.TestCase):
    def make(self, extra=()):
        rng = np.random.default_rng(1)
        pal = rng.integers(0, 256, 768, dtype=np.uint8).tobytes()
        p = wadfile.Palette(pal)
        pic = lambda w, h, off=(0, 0): wadfile.encode(Image.new("RGBA", (w, h), (200, 60, 60, 255)), p, off)
        w = wadfile.Wad(struct.pack("<4sii", b"IWAD", 0, 12))
        for name, data in [("PLAYPAL", pal), ("FREEDOOM", b""), ("DEHACKED", b"[STRINGS]\nGOTSTIM = x\n"), ("E1M1", b""),
                           ("THINGS", b"12345"), ("TITLEPIC", pic(320, 200)), ("M_DOOM", pic(159, 37, (13, -16))),
                           ("M_NGAME", pic(90, 15)), ("STBAR", pic(320, 32)), ("STFST01", pic(24, 29, (-5, -2))),
                           ("BAR1A0", pic(23, 32, (11, 30))), ("BCRATEL1", pic(32, 64)), ("BCRATER1", pic(32, 64)), *extra]:
            w.add(name, data)
        return w

    def test_pictures_survive(self):
        w = self.make()
        p = wadfile.Palette(w.get("PLAYPAL"))
        a = np.zeros((200, 9, 4), dtype=np.uint8)
        a[..., :3] = p.rgb[7]
        a[3:180, 2:7, 3] = 255                                    # longer than one post, holes around it
        a[50:60, 4, 3] = 0
        back = np.array(wadfile.decode(wadfile.encode(Image.fromarray(a, "RGBA"), p, (4, 5)), p))
        self.assertTrue((back[..., 3] == a[..., 3]).all())
        self.assertLess(np.abs(back[100, 4, :3].astype(int) - p.rgb[7]).max(), 60)

    def test_builds(self):
        tmp = tempfile.mkdtemp()
        src, out = os.path.join(tmp, "in.wad"), os.path.join(tmp, "out.wad")
        old = self.make()
        with open(src, "wb") as f:
            f.write(old.bytes())
        argv, sys.argv = sys.argv, ["build.py", src, out]
        try:
            build.main()
        finally:
            sys.argv = argv
        with open(out, "rb") as f:
            new = wadfile.Wad(f.read())
        self.assertEqual((new.kind, new.get("THINGS")), (b"IWAD", b"12345"))          # levels untouched
        self.assertNotEqual(new.get("TITLEPIC"), old.get("TITLEPIC"))
        self.assertTrue(new.has("MELOOM") and new.has("HELP2"))
        self.assertIn(b"GOTSTIM = Half a melon", new.get("DEHACKED"))
        w, h, left, top = wadfile.size(new.get("BAR1A0"))
        self.assertEqual(h - top, 2)                                                 # stands where the barrel stood
        self.assertEqual(wadfile.size(new.get("BCRATEL1"))[:2], (32, 64))            # walls keep their size

    def test_only_freedoom(self):
        tmp = tempfile.mkdtemp()
        w = self.make()
        w.lumps = [x for x in w.lumps if x[0] != "FREEDOOM"]
        with open(os.path.join(tmp, "in.wad"), "wb") as f:
            f.write(w.bytes())
        argv, sys.argv = sys.argv, ["build.py", os.path.join(tmp, "in.wad"), os.path.join(tmp, "out.wad")]
        try:
            with self.assertRaises(SystemExit):
                build.main()
        finally:
            sys.argv = argv


if __name__ == "__main__":
    unittest.main()
