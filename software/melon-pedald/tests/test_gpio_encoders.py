"""GPIO rotary encoders (relative knobs): Pedal.step() and the pin parser. No GPIO hardware needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_gpio_encoders.py -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import gpio_input, tuner                       # noqa: E402
from melon_pedald.catalog import Control, Plugin                 # noqa: E402
from melon_pedald.chain import TUNER_INST                        # noqa: E402
from melon_pedald.__main__ import ENC_STEPS, Pedal               # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import CHARSET, SLOTS, PresetStore     # noqa: E402
from tests.test_chain import COSTS, Recorder, costs              # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402


TUNER_URI = "https://github.com/melon-audio/melon-tuner"


def tuner_plugin():
    c = [Control("param", TUNER_URI + ":tuning", "Tuning", 0, len(tuner.TUNINGS) - 1, 0,
                 choices=[(float(i), t[0]) for i, t in enumerate(tuner.TUNINGS)]),
         Control("param", TUNER_URI + ":reference", "Reference", 430, 450, 440),
         Control("param", TUNER_URI + ":mute", "Mute", 0, 1, 0, toggled=True)]
    return Plugin(TUNER_URI, "Melon Tuner", "/fake", ["in"], ["out"], c, readout=TUNER_URI + ":readout")


class EncoderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.pl = synth()
        self.pedal = Pedal(Recorder(), [self.pl], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=False), PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        self.pedal.load(0)

    def v(self, sid):
        return self.pedal.values[self.pl.control(sid).key]

    def knob_of(self, sid):
        for page, controls in enumerate(self.pedal.layout()):
            for k, c in enumerate(controls):
                if c and c.short_id == sid:
                    return page, k
        raise KeyError(sid)

    def on(self, sid):
        self.pedal.page, k = self.knob_of(sid)
        return k

    def test_list_moves_one_option_per_click(self):
        k = self.on("mode")
        self.pedal.step(k, +1)
        self.assertEqual(self.v("mode"), 1.0)
        self.pedal.step(k, +1, accel=4)                 # speed never skips options
        self.assertEqual(self.v("mode"), 2.0)
        for _ in range(5):
            self.pedal.step(k, -1)
        self.assertEqual(self.v("mode"), 0.0)           # stops at the first option

    def test_continuous_no_pickup_and_accel(self):
        k = self.on("param1")                           # 0..100, default 50 (not integer)
        self.pedal.step(k, +1)
        self.assertAlmostEqual(self.v("param1"), 50 + 100 / ENC_STEPS)
        self.pedal.step(k, +1, accel=4)
        self.assertAlmostEqual(self.v("param1"), 50 + 5 * 100 / ENC_STEPS)
        for _ in range(200):
            self.pedal.step(k, -1, accel=4)
        self.assertEqual(self.v("param1"), 0.0)         # clamped
        self.assertTrue(any("param1" in c for c in self.pedal.engine.log))

    def test_toggle(self):
        k = self.on("snap")
        self.pedal.step(k, +1)
        self.assertEqual(self.v("snap"), 1.0)
        self.pedal.step(k, -1)
        self.assertEqual(self.v("snap"), 0.0)

    def test_browser_and_save(self):
        p = self.pedal
        p.open_browser()
        p.sel = 0
        p.step(0, +1)
        self.assertEqual(p.sel, 1)
        p.step(0, -5)
        self.assertEqual(p.sel, 0)
        p.step(1, +1)                                   # other knobs do nothing here
        self.assertEqual(p.sel, 0)
        p.back()
        p.open_save()
        p.save_cursor, p.save_slot = 0, 0
        p.save_name[0] = CHARSET[0]
        p.step(1, +1)
        self.assertEqual(p.save_name[0], CHARSET[1])
        p.step(1, -2)
        self.assertEqual(p.save_name[0], CHARSET[-1])   # letters wrap around
        p.step(2, +3)
        self.assertEqual(p.save_slot, 3)
        p.step(2, +SLOTS)
        self.assertEqual(p.save_slot, SLOTS - 1)

    def test_safely_takes_the_lock(self):
        seen = []
        self.pedal.safely(lambda: seen.append(self.pedal.lock._is_owned()))
        self.assertEqual(seen, [True])

    def test_parse_pins(self):
        self.assertEqual(gpio_input.parse_pins(gpio_input.ENCODERS_TEXT), gpio_input.ENCODERS)
        self.assertEqual(gpio_input.parse_pins("13:6:18"), [(13, 6, 18)])
        with self.assertRaises(ValueError):
            gpio_input.parse_pins("6:13")


class FootswitchTunerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.pl = synth()
        self.pedal = Pedal(Recorder(), [self.pl, tuner_plugin()], ["system:capture_1"],
                           ["system:playback_1", "system:playback_2"],
                           Display(enabled=False), PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        self.pedal.load(0)
        self.log = self.pedal.engine.log

    def links(self):
        return self.pedal.engine.links

    def test_press_toggles_bypass(self):
        p = self.pedal
        p.foot_press()
        self.assertTrue(p.bypassed)
        p.foot_press()
        self.assertFalse(p.bypassed)

    def test_hold_opens_muted_tuner_and_press_leaves(self):
        p = self.pedal
        p.foot_press()                       # press ...
        p.foot_hold()                        # ... becomes a hold
        self.assertFalse(p.bypassed)         # bypass not switched by the hold
        self.assertIsNotNone(p.tuner_block)
        self.assertTrue(p.tuner_visible)
        self.assertIn(f"add {TUNER_URI} {TUNER_INST}", self.log)
        fx = f"effect_{TUNER_INST}:in"
        self.assertIn(("system:capture_1", fx), self.links())
        self.assertFalse([l for l in self.links() if l[1].startswith("system:playback")])   # muted
        p.turn(0, 127)                       # NexFoot knobs do nothing
        p.step(0, +1)                        # encoder 1 = tuning
        self.assertEqual(p.tuner_state()["tuning"], tuner.TUNINGS[1][0])
        p.foot_press()                       # leave
        p.foot_hold()                        # same press held: must not re-open
        self.assertIsNone(p.tuner_block)
        self.assertIn(f"remove {TUNER_INST}", self.log)
        self.assertTrue([l for l in self.links() if l[1].startswith("system:playback")])
        self.assertFalse([l for l in self.links() if l[1] == fx])
        p.foot_press()
        p.foot_hold()                        # next time: the chosen tuning is kept
        self.assertEqual(p.tuner_state()["tuning"], tuner.TUNINGS[1][0])

    def test_knob_press_leaves_tuner(self):
        p = self.pedal
        p.foot_press()
        p.foot_hold()
        p.press_down(2)
        p.press_up(2)
        self.assertIsNone(p.tuner_block)
        self.assertTrue(self.pedal.block.on)  # the press did not also switch the block off

    def test_reading_goes_to_display(self):
        p = self.pedal
        got = []
        p.display.tuner = got.append
        p.foot_press()
        p.foot_hold()
        p.on_patch(TUNER_INST, TUNER_URI + ":readout", 110.0)
        self.assertEqual(got[-1]["note"], "A")
        p.on_patch(0, TUNER_URI + ":readout", 110.0)          # other instances: ignored
        self.assertEqual(len(got), 1)

    def test_no_tuner_installed(self):
        p = self.pedal
        p.plugins = [self.pl]
        p.foot_press()
        p.foot_hold()
        self.assertIsNone(p.tuner_block)
        self.assertFalse(p.bypassed)


if __name__ == "__main__":
    unittest.main()
