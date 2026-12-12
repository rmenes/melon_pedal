"""Hardware settings from the app: knob <- encoder mapping, reverse, learn mode, screen flip, remote API.

Run from software/melon-pedald:   python3 -m unittest tests/test_hardware.py -v
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import hardware                                # noqa: E402
from melon_pedald.__main__ import ENC_STEPS, Pedal               # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder, costs              # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402


class FakeClient:
    def __init__(self):
        self.got = []

    def send(self, msg):
        self.got.append(msg)


class HardwareTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "hardware.json")
        self.pl = synth()
        self.sent = []
        disp = Display(enabled=False)
        disp._send = lambda m: self.sent.append(dict(m, flip=m.get("flip", disp.flip), theme=m.get("theme", disp.theme))
                                                if m.get("op") == "update" else m)
        self.pedal = Pedal(Recorder(), [self.pl], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           disp, PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        self.pedal.hw = hardware.HardwareSettings(self.path)
        self.pedal.load(0)
        self.pedal.page = 0           # page 1: Mode, Sound, Param 1, Param 2

    def v(self, sid):
        return self.pedal.values[self.pl.control(sid).key]

    def test_default_is_one_to_one(self):
        self.pedal.hw_turn(2, +1)                                   # encoder 3 -> knob 3 = Param 1
        self.assertAlmostEqual(self.v("param1"), 50 + 100 / ENC_STEPS)

    def test_remap_and_reverse(self):
        p = self.pedal
        p.set_knob_map(2, turn=0, reverse=True)                     # knob 3 now turned by encoder 1, reversed
        p.set_knob_map(0, turn=2)                                   # knob 1 by encoder 3
        p.hw_turn(0, +1)
        self.assertAlmostEqual(self.v("param1"), 50 - 100 / ENC_STEPS)
        p.hw_turn(2, +1)
        self.assertEqual(self.v("mode"), 1.0)                       # knob 1 = Mode
        saved = json.load(open(self.path))
        self.assertEqual(saved["knobs"][2], {"turn": 0, "press": 2, "reverse": True})
        again = hardware.HardwareSettings(self.path)                # kept across restarts
        self.assertEqual(again.knobs, p.hw.knobs)

    def test_press_mapping(self):
        p = self.pedal
        p.set_knob_map(0, press=3)                                  # knob 1 (A = bypass) pressed by encoder 4
        p.set_knob_map(3, press=0)
        p.hw_press(3, True)
        p.hw_press(3, False)
        self.assertTrue(p.bypassed)
        p.hw_press(0, True)                                         # knob 4 now: D = next plugin on release
        self.assertTrue(p.down[3])
        p.hw_press(0, False)
        self.assertFalse(p.down[3])

    def test_learn_reports_but_does_not_act(self):
        p = self.pedal
        got = []
        p.hw_listener = got.append
        p.hw_learn = True
        p.hw_turn(2, -1)
        p.hw_press(1, True)
        p.hw_press(1, False)
        self.assertEqual(self.v("param1"), 50.0)
        self.assertFalse(any(p.down))
        self.assertEqual(got, [{"enc": 2, "kind": "turn", "dir": -1}, {"enc": 1, "kind": "press"}])

    def test_bad_values_refused(self):
        with self.assertRaises(ValueError):
            self.pedal.set_knob_map(0, turn=4)
        with self.assertRaises(ValueError):
            self.pedal.set_knob_map(5, turn=0)

    def test_flip_sent_and_saved(self):
        p = self.pedal
        p.set_flip(True)
        self.assertTrue(json.load(open(self.path))["flip"])
        self.assertTrue(self.sent[-1]["flip"])
        p.show_page()                                               # every full update carries it
        self.assertTrue(self.sent[-1]["flip"])
        p.reset_hardware()
        self.assertFalse(p.hw.flip)
        self.assertEqual(p.hw.knobs, hardware.default_knobs())

    def test_theme_sent_saved_and_kept_on_reset(self):
        p = self.pedal
        p.set_theme("gothic-melon")
        self.assertEqual(json.load(open(self.path))["theme"], "gothic-melon")
        self.assertEqual(self.sent[-1]["theme"], "gothic-melon")
        p.show_page()                                               # every full update carries it
        self.assertEqual(self.sent[-1]["theme"], "gothic-melon")
        self.assertEqual(hardware.HardwareSettings(self.path).theme, "gothic-melon")
        with self.assertRaises(ValueError):
            p.set_theme("banana")
        p.reset_hardware()                                          # reset is about wiring: the theme stays
        self.assertEqual(p.hw.theme, "gothic-melon")

    def test_theme_remote_api(self):
        p = self.pedal
        hub = RemoteHub(port=0)
        hub.pedal = p
        seen = []
        hub.broadcast = seen.append
        c = FakeClient()
        hub._handle(c, b'{"op":"get","what":"hw"}')
        hw = c.got[-1]
        self.assertEqual(hw["theme"], "watermelon")
        self.assertEqual([t["key"] for t in hw["themes"]], list(hardware.THEME_KEYS))
        hub._handle(c, b'{"op":"hw_set","theme":"blood-melon"}')
        self.assertEqual(seen[-1]["theme"], "blood-melon")
        hub._handle(c, b'{"op":"hw_set","boot_anim":true}')
        self.assertEqual(self.sent[-1], {"op": "boot_anim"})
        hub._handle(c, b'{"op":"hw_set","theme":"banana"}')
        self.assertEqual(c.got[-1]["ev"], "error")
        self.assertEqual(p.hw.theme, "blood-melon")

    def test_remote_api(self):
        p = self.pedal
        hub = RemoteHub(port=0)
        hub.pedal = p
        p.hw_listener = hub._hw_input
        seen = []
        hub.broadcast = seen.append
        c = FakeClient()
        hub._handle(c, json.dumps({"op": "hw_set", "knob": 1, "turn": 3, "reverse": True}).encode())
        self.assertEqual(seen[-1]["ev"], "hw")
        self.assertEqual(seen[-1]["knobs"][1], {"turn": 3, "press": 1, "reverse": True})
        hub._handle(c, b'{"op":"hw_set","flip":true}')
        self.assertTrue(seen[-1]["flip"])
        p.hw_turn(0, 1)                                             # nobody watching: no event
        self.assertFalse([m for m in seen if m.get("ev") == "hw_input"])
        hub._handle(c, b'{"op":"hw_watch","on":true,"learn":true}')
        self.assertTrue(p.hw_learn)
        p.hw_turn(0, 1)
        self.assertEqual(seen[-1], {"ev": "hw_input", "enc": 0, "kind": "turn", "dir": 1})
        self.assertEqual(self.v("mode"), 1.0)                       # learning: knob 1 did not move again
        hub._handle(c, b'{"op":"hw_watch","on":false}')
        self.assertFalse(p.hw_learn)
        hub._handle(c, b'{"op":"get","what":"hw"}')
        self.assertEqual(c.got[-1]["ev"], "hw")
        self.assertFalse([m for m in c.got if m.get("ev") == "error"])

    def test_watch_expiry_ends_learn(self):
        p = self.pedal
        hub = RemoteHub(port=0)
        hub.pedal = p
        p.hw_listener = hub._hw_input
        hub.broadcast = lambda m: None
        p.hw_learn = True
        hub.hw_watch_until = 0.0                                    # expired
        p.hw_turn(2, +1)
        self.assertFalse(p.hw_learn)
        self.assertAlmostEqual(self.v("param1"), 50 + 100 / ENC_STEPS)


if __name__ == "__main__":
    unittest.main()
