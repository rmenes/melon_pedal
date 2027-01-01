"""The pedal's side of Melon Arcade (arcade.py): Games tab entry only when installed, starting the real arcade
process, its frames in shared memory, and every way of leaving (knob 1, tuner, preset change, arcade quits).

Run from software/melon-pedald:   python3 -m unittest tests/test_arcade_link.py -v
"""
import os
import signal
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from melon_pedald import arcade                                   # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402
from test_chain import COSTS, IDX, PLUGINS, Recorder, costs       # noqa: E402

REPO_ARCADE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "melon-arcade"))


class ArcadeLinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["MELON_ROMS_DIR"] = os.path.join(self.tmp, "roms")
        os.environ["MELON_ARCADE_DATA"] = os.path.join(self.tmp, "data")
        self.frame = os.path.join(self.tmp, "fb")
        arcade.FRAME = self.frame
        self.old_dirs = arcade.DIRS[:]
        arcade.DIRS[:] = [REPO_ARCADE]
        p = self.pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                               Display(enabled=True, port=59999), PresetStore(os.path.join(self.tmp, "p.json")),
                               costs(COSTS))
        p.load(IDX["Dirt"])
        self.sent = []
        p.display._send = self.sent.append

    def tearDown(self):
        a = getattr(self.pedal, "arcade", None)
        if a is not None:
            a.stop()
        arcade.DIRS[:] = self.old_dirs

    def started(self):
        p = self.pedal
        p.enter_game("arcade")
        self.assertEqual(p.mode, "arcade")
        self.assertIn({"op": "external", "on": True, "path": self.frame}, self.sent)
        for _ in range(100):                                      # the arcade draws its launcher
            if os.path.exists(self.frame) and os.path.getsize(self.frame) > 16:
                with open(self.frame, "rb") as f:
                    if f.read(4) == b"MLFB":
                        return
            time.sleep(0.1)
        self.fail("no frame from the arcade")

    def test_games_tab_only_when_installed(self):
        p = self.pedal
        p.open_browser()
        p.tab = "games"
        self.assertIn("arcade", [g[0] for g in p.browser_rows()])
        arcade.DIRS[:] = [os.path.join(self.tmp, "nothing")]
        self.assertNotIn("arcade", [g[0] for g in p.browser_rows()])

    def test_chosen_from_the_games_tab_like_on_the_pedal(self):
        p = self.pedal
        p.open_browser()
        while p.tab != "games":
            p.menu_press(1)                                       # knob 2: next tab
        p.step(0, 10)                                             # knob 1: down to the last row
        self.assertEqual(p.browser_rows()[p.sel][0], "arcade")
        p.menu_press(3)                                           # knob 4: play
        self.assertEqual(p.mode, "arcade")
        self.assertTrue(p.arcade.running)

    def test_knob_1_quits(self):
        p = self.pedal
        self.started()
        proc = p.arcade.proc
        p.press_down(0)
        p.press_up(0)
        self.assertEqual(p.mode, "play")
        self.assertIsNotNone(proc.poll())                         # the process is gone
        self.assertIn({"op": "external", "on": False, "path": None}, self.sent)
        p.step(0, 2)                                              # knobs work normally again

    def test_knobs_and_pad_do_nothing_while_it_runs(self):
        p = self.pedal
        self.started()
        c = p.page_controls()[0]
        v = p.values[c.key]
        p.step(0, 5)
        p.turn(0, 127)
        p.press_down(3)
        p.press_up(3)
        self.assertEqual((p.values[c.key], p.mode), (v, "arcade"))
        p.foot_press()                                            # the footswitch still bypasses
        self.assertTrue(p.bypassed)
        self.assertEqual(p.mode, "arcade")

    def to_outputs(self):
        return [l for l in self.pedal.engine.links if l[1].startswith("system:playback")]

    def test_doom_mutes_the_guitar_and_takes_the_footswitch(self):
        p = self.pedal
        self.started()
        links = self.to_outputs()
        self.assertTrue(links)
        told = []
        p.arcade.send = lambda **m: told.append(m)
        p.arcade._message(p.arcade.proc, {"mute": True, "foot": True})       # what the arcade says when Doom starts
        self.assertEqual(self.to_outputs(), [])
        p.route()                                                 # anything that reconnects the chain: still muted
        self.assertEqual(self.to_outputs(), [])
        p.foot_press()
        p.foot_hold()                                             # held: keeps firing, no tuner
        p.foot_release()
        self.assertEqual((p.bypassed, p.tuner_block, p.mode), (False, None, "arcade"))
        self.assertEqual(told, [{"foot": 1, "down": True}, {"foot": 1, "down": False}])
        p.step(0, -2, 1)
        p.press_down(3)
        p.press_up(3)
        self.assertEqual(told[2:], [{"turn": 0, "d": -2, "a": 1}, {"press": 3, "down": True}, {"press": 3, "down": False}])
        p.arcade._message(p.arcade.proc, {"mute": False, "foot": False})     # back in the launcher
        self.assertEqual(sorted(self.to_outputs()), sorted(links))
        p.foot_press()
        self.assertTrue(p.bypassed)

    def test_guitar_comes_back_however_the_game_ends(self):
        p = self.pedal
        self.started()
        links = sorted(self.to_outputs())
        p.arcade._message(p.arcade.proc, {"mute": True, "foot": True})
        p.press_down(0)                                           # knob 1
        self.assertEqual((sorted(self.to_outputs()), p.arcade.foot), (links, False))
        p.press_up(0)
        self.started()
        proc = p.arcade.proc
        p.arcade._message(proc, {"mute": True, "foot": True})
        self.assertEqual(self.to_outputs(), [])
        proc.kill()                                               # a crash
        for _ in range(50):
            if p.mode == "play":
                break
            time.sleep(0.1)
        self.assertEqual((p.mode, sorted(self.to_outputs())), ("play", links))
        p.arcade._message(proc, {"mute": True, "foot": True})     # a message that comes too late changes nothing
        self.assertEqual(sorted(self.to_outputs()), links)

    def test_preset_change_from_elsewhere_stops_it(self):
        p = self.pedal
        self.started()
        proc = p.arcade.proc
        p.show_page()
        self.assertEqual(p.mode, "play")
        self.assertIsNotNone(proc.poll())

    def test_arcade_quitting_by_itself(self):
        p = self.pedal
        self.started()
        p.arcade.proc.send_signal(signal.SIGTERM)                 # as if its own Quit was chosen
        for _ in range(50):
            if p.mode == "play":
                break
            time.sleep(0.1)
        self.assertEqual(p.mode, "play")
        self.assertIn({"op": "external", "on": False, "path": None}, self.sent)


if __name__ == "__main__":
    unittest.main()
