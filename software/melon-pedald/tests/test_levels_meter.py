"""Level meter, level check and preset level (level_meter.py, melon-mix "levels"). No JACK needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_levels_meter.py -v
"""
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import level_meter                                      # noqa: E402
from melon_pedald.__main__ import Pedal                                   # noqa: E402
from melon_pedald.display import Display                                  # noqa: E402
from melon_pedald.mixer import Mixer                                      # noqa: E402
from melon_pedald.presets import PresetStore                              # noqa: E402
from tests.test_chain import COSTS, IDX, PLUGINS, Recorder, costs         # noqa: E402


def amp(dbfs):
    return 10 ** (dbfs / 20)


def ms(dbfs):
    return 10 ** (dbfs / 10)


class FakePedal:
    def __init__(self):
        self.capture = ["system:capture_1"]
        self.split_block = None
        self.bypassed = False
        self.level = 0.0
        self.input_dbu = None


class JudgeTest(unittest.TestCase):
    def test_zones(self):
        self.assertEqual(level_meter.judge_input(-80)[0], "none")
        self.assertEqual(level_meter.judge_input(-0.5)[0], "clip")
        v, msg, adj = level_meter.judge_input(-3)
        self.assertEqual((v, adj), ("hot", -6))
        self.assertIn("down about 6 dB", msg)
        self.assertEqual(level_meter.judge_input(-9)[0], "good")
        self.assertEqual(level_meter.judge_input(-12)[0], "good")
        v, msg, adj = level_meter.judge_input(-18)
        self.assertEqual((v, adj), ("low", 9))
        self.assertIn("up about 9 dB", msg)
        self.assertEqual(level_meter.judge_input(-40)[0], "very_low")

    def test_nam_note(self):
        self.assertIn("INPUT_DBU", level_meter.judge_input(-18, nam_calibrated=True)[1])
        self.assertNotIn("INPUT_DBU", level_meter.judge_input(-9, nam_calibrated=True)[1])


class MeterTest(unittest.TestCase):
    def setUp(self):
        self.pedal = FakePedal()
        self.live, self.results = [], []
        self.m = level_meter.LevelMeter(self.pedal, on_live=self.live.append, on_result=self.results.append)

    def play(self, seconds, in_pk, in_rms, out_pk, out_rms, t0=0.0, step=0.1):
        t = t0
        n = int(round(seconds / step))
        for _ in range(n + 1):
            self.m.feed({"in": [amp(in_pk), 0.0], "out": [amp(out_pk), amp(out_pk)]},
                        {"in": [ms(in_rms), 0.0], "out": [ms(out_rms), ms(out_rms)], "frames": 4800}, now=t)
            t += step
        return t

    def test_check_good_input_and_louder_sound(self):
        m = self.m
        m.feed({"in": [0, 0], "out": [0, 0]}, None, now=0.0)       # the first reading after a pause is skipped
        m.check = None
        m.start_check(5)
        m.check["until"] = 5.0
        self.play(5.2, in_pk=-9, in_rms=-25, out_pk=-4, out_rms=-21, t0=0.1)
        self.assertEqual(len(self.results), 1)
        r = self.results[0]
        self.assertEqual(r["verdict"], "good")
        self.assertAlmostEqual(r["in_peak"], -9.0, places=1)
        self.assertAlmostEqual(r["diff_db"], 4.0, places=1)
        self.assertAlmostEqual(r["match_db"], -4.0, places=1)
        self.assertIn("4.0 dB louder", r["match_msg"])
        self.assertIsNone(m.check)

    def test_silence_doesnt_count_for_the_match(self):
        m = self.m
        m.feed({"in": [0, 0], "out": [0, 0]}, None, now=0.0)
        m.start_check(5)
        m.check["until"] = 5.0
        t = self.play(1.0, in_pk=-9, in_rms=-25, out_pk=-9, out_rms=-25, t0=0.1)     # 1 s of playing
        self.play(4.2, in_pk=-70, in_rms=-80, out_pk=-70, out_rms=-80, t0=t)         # then nothing
        r = self.results[0]
        self.assertIsNone(r["diff_db"])
        self.assertIn("Not enough playing", r["match_msg"])

    def test_bypassed_and_output_clip(self):
        m = self.m
        self.pedal.bypassed = True
        m.feed({"in": [0, 0], "out": [0, 0]}, None, now=0.0)
        m.start_check(5)
        m.check["until"] = 5.0
        self.play(5.2, in_pk=-9, in_rms=-25, out_pk=-0.2, out_rms=-25, t0=0.1)
        r = self.results[0]
        self.assertIsNone(r["match_db"])
        self.assertIn("bypassed", r["match_msg"])
        self.assertIn("output reaches", r["out_msg"])

    def test_live_is_throttled_and_uses_the_left_output_with_the_split(self):
        m = self.m
        m.watch(True)
        self.pedal.split_block = object()
        m.feed({"in": [0, 0], "out": [0, 0]}, None, now=0.0)
        for i in range(10):          # 1 s of readings every 0.1 s -> about 5 updates
            m.feed({"in": [amp(-12), 0], "out": [amp(-6), amp(-1)]},
                   {"in": [ms(-30), 0], "out": [ms(-20), ms(-3)], "frames": 4800}, now=1.0 + i * 0.1)
        self.assertIn(len(self.live), (5, 6))
        self.assertAlmostEqual(self.live[-1]["out_peak"], -6.0, places=1)        # Right (+ cab) left out
        self.assertAlmostEqual(self.live[-1]["in_rms"], -30.0, places=1)

    def test_wants(self):
        self.assertFalse(self.m.wants())
        self.m.set_lcd(True)
        self.assertTrue(self.m.wants())
        self.m.set_lcd(False)
        self.assertEqual(self.live[-1], None)            # the LCD meter goes away
        self.m.watch(True)
        self.assertTrue(self.m.wants())


class FakeMixer(Mixer):
    def __init__(self):
        super().__init__(port=1)
        self.ok, self.version, self.gains = True, 2, []

    def ping(self):
        return True

    def gain(self, db, ms=0):
        self.gains.append(round(db, 2))

    def fade_to(self, side, ms=0):
        self.side = side


class PresetLevelTest(unittest.TestCase):
    def test_level_saved_loaded_edited_and_unity_in_bypass(self):
        tmp = tempfile.mkdtemp()
        p = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                  Display(enabled=False), PresetStore(os.path.join(tmp, "p.json")), costs(COSTS))
        p.mixer = FakeMixer()
        p.load(IDX["Dirt"])
        p.save_preset(0, "Crunch")
        p.set_level(-4.0)
        self.assertEqual(p.mixer.gains[-1], -4.0)
        self.assertTrue(p.edited)
        p.save_preset(0, "Crunch")
        self.assertFalse(p.edited)
        p.set_bypass(True)
        self.assertEqual(p.mixer.gains[-1], 0.0)                 # bypass = the dry guitar
        p.set_bypass(False)
        self.assertEqual(p.mixer.gains[-1], -4.0)
        p.load(IDX["Chorus"])
        p.set_level(0.0)
        p.save_preset(1, "Wobble")
        p.load_preset(1)
        self.assertEqual(p.level, 0.0)
        p.load_preset(0)
        self.assertEqual(p.level, -4.0)
        self.assertEqual(p.mixer.gains[-1], -4.0)
        p.set_level(99)
        self.assertEqual(p.level, 12.0)                          # clamped
        self.assertEqual(p.snapshot()["level"], 12.0)


if __name__ == "__main__":
    unittest.main()


class RemoteLevelTest(unittest.TestCase):
    def test_level_ops(self):
        import json
        import socket
        import time
        from melon_pedald.remote import RemoteHub
        hub = RemoteHub(port=0)
        display = hub.wrap(Display(enabled=False))
        p = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1"], display,
                  PresetStore(os.path.join(tempfile.mkdtemp(), "p.json")), costs(COSTS))
        p.mixer = FakeMixer()
        p.level_meter = level_meter.LevelMeter(p)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        hub.addr = ("127.0.0.1", port)
        hub.start(p)
        p.load(IDX["Dirt"])
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        f = s.makefile("r")

        def send(m):
            s.sendall((json.dumps(m) + "\n").encode())

        def until(pred, what):
            t = time.time() + 5
            while time.time() < t:
                m = json.loads(f.readline())
                if pred(m):
                    return m
            self.fail(f"no {what}")

        send({"op": "hello"})
        until(lambda m: m.get("ev") == "hello" and "levels" in m["features"], "hello with levels")
        m = until(lambda m: m.get("ev") == "level", "level")
        self.assertTrue(m["available"])
        self.assertEqual(m["target"], [-12, -6])
        send({"op": "level_set", "db": -3.5})
        until(lambda m: m.get("ev") == "level" and m["level"] == -3.5, "level after set")
        self.assertEqual(p.mixer.gains[-1], -3.5)
        send({"op": "level_check", "seconds": 5})
        until(lambda m: m.get("ev") == "level" and m["checking"], "checking")
        send({"op": "level_cancel"})
        until(lambda m: m.get("ev") == "level" and not m["checking"], "cancelled")
        p.mixer.version = 1                                         # an old melon-mix: no loudness
        send({"op": "level_check"})
        until(lambda m: m.get("ev") == "error" and "update melon-mix" in m["msg"], "old melon-mix refused")
        s.close()
