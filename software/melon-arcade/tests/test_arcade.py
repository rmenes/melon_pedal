"""Melon Arcade tests: the libretro front-end against a tiny fake core (tests/fakecore.c, built with cc),
the resampler, the ROM library, the shared-memory frame, the screens and a whole launcher -> game -> menu ->
quit run with fake pad presses. No real cores, JACK or LCD needed.

Run from software/melon-arcade:   python3 -m unittest discover -s tests -v
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "melon-display"))

from melon_arcade import frame, library, libretro as lr   # noqa: E402
from melon_arcade.audio import Resampler                  # noqa: E402

CORES = tempfile.mkdtemp()
CORE = os.path.join(CORES, "nestopia_libretro.so")
CC = shutil.which("cc") or shutil.which("gcc")
if CC:
    subprocess.run([CC, "-shared", "-fPIC", "-O2", "-o", CORE, os.path.join(HERE, "fakecore.c")], check=True)
ROM = b"NES\x1a" + bytes(16 * 1024)


@unittest.skipUnless(CC, "needs a C compiler for the fake core")
class CoreTest(unittest.TestCase):
    def make(self, **kw):
        tmp = tempfile.mkdtemp()
        self.frames, self.sound = [], []
        bits = kw.pop("bits", 0)
        return lr.Core(CORE, tmp, tmp, on_video=lambda px, w, h: self.frames.append((px.copy(), w, h)),
                       on_audio=lambda s, r: self.sound.append((s, r)), input_bits=lambda: bits, **kw)

    def test_runs_a_game(self):
        c = self.make(bits=(1 << lr.A) | (1 << lr.START))
        c.load("/x/game.nes", ROM)
        self.assertEqual((round(c.fps), round(c.sample_rate)), (60, 32040))
        for _ in range(3):
            c.run()
        px, w, h = self.frames[-1]
        self.assertEqual((w, h, px.shape), (256, 224, (224, 256)))
        self.assertEqual(px[0, 0], 0xF800)                        # RGB565 as the core made it
        self.assertEqual(px[5, 5] & 0x7FF, (1 << lr.A) | (1 << lr.START))   # the pad bits reached the core
        s, rate = self.sound[-1]
        self.assertEqual((s.shape, rate), ((534, 2), 32040.0))
        c.close()

    def test_states_sram_and_reload(self):
        c = self.make()
        c.load("/x/game.nes", ROM)
        for _ in range(5):
            c.run()
        st = c.save_state()
        c.run()
        c.run()
        self.assertTrue(c.load_state(st))
        self.assertEqual(c.lib.fake_frame(), 5)
        ram = c.sram()
        self.assertEqual((len(ram), ram[0]), (8192, 6))      # written on every frame (7 so far)
        c.close()
        c2 = self.make()                                          # same core again: clean (dlclose)
        self.assertEqual(c2.lib.fake_inits(), 1)
        c2.load("/x/game.nes", ROM)
        c2.set_sram(b"\x09" + bytes(10))
        self.assertEqual(c2.sram()[0], 9)
        c2.close()

    def test_bad_rom_is_refused(self):
        c = self.make()
        with self.assertRaises(lr.CoreError):
            c.load("/x/bad.nes", b"nope")
        c.close()


class ResamplerTest(unittest.TestCase):
    def test_rate_and_continuity(self):
        r = Resampler(32040, 48000)
        t = np.arange(32040) / 32040
        x = np.stack([np.sin(2 * np.pi * 440 * t)] * 2, -1).astype(np.float32)
        out = np.vstack([r(x[i:i + 534]) for i in range(0, len(x), 534)])
        self.assertAlmostEqual(len(out), 48000, delta=3)
        ref = np.sin(2 * np.pi * 440 * (np.arange(len(out)) * 32040 / 48000 - 1) / 32040)
        self.assertLess(np.abs(out[100:-100, 0] - ref[100:-100]).max(), 0.02)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.roms, self.data = tempfile.mkdtemp(), tempfile.mkdtemp()
        files = ["NES/Super Mario Bros (USA) [!].nes", "NES/Hacks/Zelda.nes", "SNES/Super Metroid (USA).sfc",
                 "Genesis/Sonic The Hedgehog (USA, Europe).md", "genesis/Alex Kidd.sms", "loose.smc",
                 "NES/.hidden.nes", "NES/readme.txt", "SNES/._Super Metroid.sfc"]
        for f in files:
            p = os.path.join(self.roms, f)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(ROM)
        with zipfile.ZipFile(os.path.join(self.roms, "Contra.zip"), "w") as z:
            z.writestr("Contra (USA).nes", ROM)
        self.lib = library.Library(self.roms, self.data, core_dirs=[CORES])

    def test_scan_and_names(self):
        g = self.lib.scan()
        self.assertEqual([x.name for x in g["nes"]], ["Contra", "Super Mario Bros", "Zelda"])
        self.assertEqual([x.name for x in g["snes"]], ["loose", "Super Metroid"])
        self.assertEqual([x.name for x in g["genesis"]], ["Alex Kidd", "Sonic The Hedgehog"])
        contra = g["nes"][0]
        self.assertEqual(contra.rom_bytes(), ("Contra (USA).nes", ROM))
        self.assertEqual(self.lib.core("nes"), CORE)
        self.assertIsNone(self.lib.core("snes"))

    def test_saves_and_recent(self):
        g = self.lib.scan()["nes"][2]                             # NES/Hacks/Zelda.nes
        self.assertTrue(self.lib.path(g, "auto").endswith("states/nes/NES - Hacks - Zelda.auto.state"))
        self.lib.write(g, "srm", b"abc")
        self.assertEqual(self.lib.read(g, "srm"), b"abc")
        self.lib.played(g)
        lib2 = library.Library(self.roms, self.data)
        lib2.scan()
        self.assertEqual([x.name for x in lib2.recent_games()], ["Zelda"])


class FrameTest(unittest.TestCase):
    def test_game_centred_and_halved(self):
        path = os.path.join(tempfile.mkdtemp(), "fb")
        out = frame.FrameOut(path)
        out.border = 0x1234
        px = np.full((224, 512), 0xF800, dtype=np.uint16)        # SNES hi-res: halved to 256
        out.show_game(px, 512, 224)
        with open(path, "rb") as f:
            data = f.read()
        magic, seq, w, h = frame.HEADER.unpack_from(data)
        self.assertEqual((magic, seq, w, h), (b"MLFB", 1, 320, 240))
        pix = np.frombuffer(data[frame.HEADER.size:], dtype=">u2").reshape(240, 320)
        self.assertEqual((pix[0, 0], pix[8, 32], pix[8, 287], pix[8, 288]), (0x1234, 0xF800, 0xF800, 0x1234))
        out.close()


class ScreensTest(unittest.TestCase):
    def test_draw(self):
        from melon_arcade import screens
        from PIL import Image
        img = screens.launcher("watermelon", "8BitDo", [("RECENT", None), ("NES", 3), ("SNES", 0), ("Genesis", 2)], 1,
                               [("Super Mario Bros", "", True), ("Zelda", "", False)], 0)
        self.assertEqual(img.size, (320, 240))
        img = screens.launcher("gothic-melon", None, [("RECENT", None)], 0, [], 0, ("No NES games yet", "a", "b"))
        self.assertEqual(img.size, (320, 240))
        img = screens.game_menu("synthwave-melon", Image.new("RGB", (320, 240), "#336699"), "Zelda", 4, 0.5, False, "Saved")
        self.assertEqual(img.size, (320, 240))


class DisplayExternalTest(unittest.TestCase):
    """melon-display shows the arcade's frames as they are (and turned round when the screen is flipped)."""

    def test_external_frames(self):
        import melon_display.__main__ as md
        from melon_display.__main__ import Screen
        tmp = tempfile.mkdtemp()                                  # the display's remembered settings: not the real ones
        md.FLIP_PATH, md.THEME_PATH = os.path.join(tmp, "flip"), os.path.join(tmp, "theme")
        md.PEDALD_HARDWARE = os.path.join(tmp, "hardware.json")

        class Lcd:
            def __init__(self):
                self.raw = []

            def show(self, img):
                pass

            def show_raw(self, data):
                self.raw.append(bytes(data))
        lcd = Lcd()
        s = Screen(lcd, boot_animation=False)
        path = os.path.join(tempfile.mkdtemp(), "fb")
        s.apply({"op": "external", "on": True, "path": path})      # the arcade is still starting: no file yet
        s.last = 0
        s.tick()
        self.assertEqual(lcd.raw, [])
        self.assertIsNotNone(s.external)                          # keeps waiting for it
        out = frame.FrameOut(path)
        px = np.zeros((240, 320), dtype=np.uint16)
        px[0, 0] = 0xF800
        out.show(px)
        s.apply({"op": "external", "on": True, "path": path})
        s.last = 0
        s.tick()
        self.assertEqual(len(lcd.raw), 1)
        self.assertEqual(lcd.raw[0][:2], b"\xf8\x00")                 # big-endian, top-left first
        s.last = 0
        s.tick()
        self.assertEqual(len(lcd.raw), 1)                         # same frame: not sent again
        s.apply({"op": "update", "flip": True})
        out.show(px)
        s.last = 0
        s.tick()
        self.assertEqual(lcd.raw[1][-2:], b"\xf8\x00")                # flipped: now bottom-right
        s.apply({"op": "update", "screen": "play", "params": []})  # the pedal's screen again
        self.assertIsNone(s.external)
        out.close()


@unittest.skipUnless(CC, "needs a C compiler for the fake core")
class ArcadeRunTest(unittest.TestCase):
    """Launcher -> play -> in-game menu -> quit to games -> quit the arcade, with fake pad presses."""

    def test_whole_run(self):
        from melon_arcade.__main__ import Arcade
        roms, data = tempfile.mkdtemp(), tempfile.mkdtemp()
        os.makedirs(os.path.join(roms, "NES"))
        with open(os.path.join(roms, "NES", "Fake Game (USA).nes"), "wb") as f:
            f.write(ROM)
        old = library.CORE_DIRS[:]
        library.CORE_DIRS[:] = [CORES]
        try:
            args = type("A", (), {"theme": "watermelon", "roms": roms, "data": data, "playback": "",
                                  "fb": os.path.join(data, "fb")})()
            import melon_arcade
            real = melon_arcade.sound_or_none
            melon_arcade.sound_or_none = lambda *a: None             # no JACK here
            app = Arcade(args)
            melon_arcade.sound_or_none = real
            app.pad.finder = lambda: []
            self.assertEqual(app.tabs()[app.tab][0], "nes")         # nothing recent: opens on NES
            for ev in [("press", "a"), ("menu",)] + [("press", "down")] * 5 + [("press", "a"), ("press", "b")]:
                app.pad.events.put(ev)
            import threading
            threading.Timer(0.3, lambda: None).start()
            app.run()
            g = app.lib.games["nes"][0]
            self.assertTrue(app.lib.has(g, "auto"))                  # leaving saved where we were
            self.assertTrue(app.lib.has(g, "srm"))
            self.assertEqual([x.name for x in app.lib.recent_games()], ["Fake Game"])
            with open(args.fb, "rb") as f:
                self.assertGreater(frame.HEADER.unpack_from(f.read())[1], 3)   # frames were shown
        finally:
            library.CORE_DIRS[:] = old


if __name__ == "__main__":
    unittest.main()
