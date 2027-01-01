"""Screen protection (LCD image retention): saver, panel off, waking, settings, and the display side.

Run from software/melon-pedald:   python3 -m unittest tests/test_screen_saver.py -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "melon-display"))

from melon_pedald import hardware                                 # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402
from test_chain import COSTS, IDX, PLUGINS, Recorder, costs       # noqa: E402


class SaverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        p = self.pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                               Display(enabled=True, port=59999), PresetStore(os.path.join(self.tmp, "p.json")),
                               costs(COSTS))
        p.hw = hardware.HardwareSettings(os.path.join(self.tmp, "hw.json"))
        p.load(IDX["Dirt"])
        self.sent = []
        p.display._send = self.sent.append
        self.t0 = p.last_input

    def idle(self, minutes):
        self.pedal.saver_check(self.t0 + minutes * 60 + 1e-3)   # + 1 ms: t0 + 300 - t0 can round below 300

    def savers(self):
        return [m["state"] for m in self.sent if m.get("op") == "saver"]

    def test_defaults_saver_then_off(self):
        self.idle(4.9)
        self.assertEqual(self.savers(), [])
        self.idle(5)
        self.assertEqual(self.savers(), ["saver"])
        self.idle(6)
        self.assertEqual(self.savers(), ["saver"])               # sent once
        self.idle(30)
        self.assertEqual(self.savers(), ["saver", "off"])

    def test_first_knob_only_wakes(self):
        p = self.pedal
        c = p.page_controls()[0]
        v = p.values[c.key]
        self.idle(5)
        p.step(0, 3)
        self.assertEqual(p.values[c.key], v)                      # didn't act
        self.assertEqual(self.savers(), ["saver", None])
        p.step(0, 3)
        self.assertNotEqual(p.values[c.key], v)                   # now it does

    def test_first_press_only_wakes(self):
        p = self.pedal
        self.idle(5)
        p.press_down(2)                                           # knob 3 = block on/off
        p.press_up(2)
        self.assertTrue(p.block.on)
        p.press_down(2)
        p.press_up(2)
        self.assertFalse(p.block.on)

    def test_footswitch_acts_and_wakes(self):
        p = self.pedal
        self.idle(5)
        p.foot_press()
        self.assertTrue(p.bypassed)
        self.assertEqual(self.savers(), ["saver", None])

    def test_never_in_a_game_or_while_recording(self):
        p = self.pedal
        p.enter_game("snake")
        self.idle(60)
        self.assertEqual(self.savers(), [])
        p.leave_game()
        p.recorder = type("R", (), {"on": True})()
        p.saver_check(self.t0 + 3600 * 2)
        self.assertEqual(self.savers(), [])

    def test_settings_off_and_saved(self):
        p = self.pedal
        p.set_screen(saver=0, screen_off=0, shift=False)
        self.idle(120)
        self.assertEqual(self.savers(), [])
        self.assertIn({"op": "update", "shift": False}, self.sent)
        hw = hardware.HardwareSettings(os.path.join(self.tmp, "hw.json"))
        self.assertEqual((hw.saver, hw.screen_off, hw.shift), (0, 0, False))
        with self.assertRaises(ValueError):
            p.set_screen(saver=7)

    def test_app(self):
        from melon_pedald.remote import RemoteHub
        hub = RemoteHub(port=0)
        hub.pedal = self.pedal
        self.idle(5)
        hub._hw_set({"saver": 10, "screen_off": 60, "shift": True})
        self.assertEqual((self.pedal.hw.saver, self.pedal.hw.screen_off), (10, 60))
        self.assertEqual(self.savers(), ["saver", None])          # changing it wakes the screen
        self.assertEqual(hub.msg_hw()["saver"], 10)


class DisplaySideTest(unittest.TestCase):
    def setUp(self):
        from melon_display.__main__ import Screen

        class Lcd:
            def __init__(self):
                self.shown, self.sleeps = [], []

            def show(self, img):
                self.shown.append(img)

            def sleep(self, on):
                self.sleeps.append(on)
        self.lcd = Lcd()
        self.s = Screen(self.lcd, boot_animation=False)
        self.s.apply({"op": "update", "screen": "play", "params": []})

    def test_saver_off_and_back(self):
        s, lcd = self.s, self.lcd
        s.apply({"op": "saver", "state": "saver"})
        s.last = 0
        s.tick()
        img = lcd.shown[-1]
        self.assertEqual(img.getpixel((0, 0)), (0, 0, 0))         # black with a slice somewhere
        self.assertGreater(len(set(img.getdata())), 3)
        s.apply({"op": "saver", "state": "off"})
        n = len(lcd.shown)
        s.tick()
        self.assertEqual((lcd.sleeps, len(lcd.shown)), ([True], n))   # panel off, nothing drawn
        s.apply({"op": "saver", "state": None})
        s.last = 0
        s.tick()
        self.assertEqual(lcd.sleeps, [True, False])
        self.assertGreater(len(lcd.shown), n)                     # the play screen again

    def test_pixel_shift(self):
        from melon_display import saver
        from PIL import Image
        img = Image.new("RGB", (320, 240), "#FFFFFF")
        out = saver.shifted(img, 2, "#000000")                    # (+1, +1)
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(out.getpixel((1, 1)), (255, 255, 255))
        self.assertIs(saver.shifted(img, 0, "#000000"), img)


if __name__ == "__main__":
    unittest.main()
