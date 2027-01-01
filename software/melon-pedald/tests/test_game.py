"""Melon Breakout: the pedal side (browser games tab, knobs forwarded, quitting) and the game itself.

Run from software/melon-pedald:   python3 -m unittest tests/test_game.py -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "melon-display"))

from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402
from test_chain import COSTS, IDX, PLUGINS, Recorder, costs       # noqa: E402


class PedalGameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=True, port=59999), PresetStore(os.path.join(self.tmp, "p.json")),
                           costs(COSTS))
        self.pedal.load(IDX["Dirt"])
        self.sent = []
        self.pedal.display._send = self.sent.append

    def open_games_tab(self):
        p = self.pedal
        p.open_browser()
        while p.tab != "games":
            p.menu_press(1)

    def test_start_play_quit(self):
        p = self.pedal
        self.open_games_tab()
        self.assertEqual(self.sent[-1]["list"]["title"], "Games")
        p.menu_press(3)
        self.assertEqual(p.mode, "game")
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "start", "game": "breakout"})
        p.step(0, 2, accel=2)                                     # GPIO encoder: clicks
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "turn", "d": 4})
        p.turn(2, 127)                                            # NexFoot: knob position
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "turn", "abs": 1.0})
        p.press_down(3)
        p.press_up(3)
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "press", "k": 3})
        self.assertEqual(p.mode, "game")
        p.press_down(0)                                           # knob 1: quit
        p.press_up(0)
        self.assertEqual(p.mode, "play")
        self.assertIn({"op": "game", "cmd": "stop"}, self.sent)
        self.assertEqual(self.sent[-1]["screen"], "play")

    def test_games_tab_lists_four_and_starts_the_chosen_one(self):
        p = self.pedal
        self.open_games_tab()
        rows = self.sent[-1]["list"]["rows"]
        self.assertEqual([r["name"] for r in rows], ["Melon Breakout", "Melon Tempest", "Melon Kaboom", "Melon Snake"])
        p.step(0, 3)                                              # knob 1: down to Snake
        p.menu_press(3)
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "start", "game": "snake"})

    def test_app_starts_a_game_by_name(self):
        from melon_pedald.remote import RemoteHub
        hub = RemoteHub(port=0)
        hub.pedal = self.pedal
        hub._hw_set({"game": "kaboom"})
        self.assertEqual(self.pedal.mode, "game")
        self.assertIn({"op": "game", "cmd": "start", "game": "kaboom"}, self.sent)
        hub._hw_set({"game": False})
        self.assertEqual(self.pedal.mode, "play")

    def test_footswitch_bypass_keeps_playing(self):
        p = self.pedal
        self.open_games_tab()
        p.menu_press(3)
        p.foot_press()
        self.assertTrue(p.bypassed)
        self.assertEqual(p.mode, "game")

    def test_play_screen_from_elsewhere_ends_game(self):
        p = self.pedal
        p.enter_game()
        p.show_page()                                             # e.g. a preset loaded from the app
        self.assertEqual(p.mode, "play")


class BreakoutTest(unittest.TestCase):
    def setUp(self):
        from melon_display import breakout
        self.b = breakout
        breakout.BEST_PATH = os.path.join(tempfile.mkdtemp(), "best.json")
        self.g = breakout.Game()

    def test_launch_bounce_and_bricks(self):
        g, b = self.g, self.b
        g.press()
        self.assertEqual(g.state, "play")
        n, t = len(g.bricks), 0.0
        while len(g.bricks) == n and t < 10:                      # the ball flies up into the bricks
            g.paddle_x = g.bx                                     # perfect player
            t += 1 / 30
            g.update(t)
        self.assertLess(len(g.bricks), n + 1)
        self.assertGreater(g.score + sum(1 for v in g.bricks.values() if v[0] == "R" and v[1] == 1), 0)

    def test_lose_lives_then_game_over_saves_best(self):
        g, b = self.g, self.b
        g.score = 77
        for _ in range(b.LIVES):
            g.press()
            g.paddle_x = 30 if g.bx > 160 else 290                # paddle far away
            g.vx, g.vy = 0.0, 300.0
            g.by = 200
            t = 0.0
            while g.state == "play" and t < 5:
                t += 1 / 30
                g.target_x = None
                g.update(t)
            g.last = None
        self.assertEqual(g.state, "over")
        self.assertEqual(b.load_best(), 77)
        g.press()
        self.assertEqual((g.state, g.lives, g.score), ("ready", b.LIVES, 0))

    def test_paddle_moves_and_stays_in(self):
        g = self.g
        g.turn(d=-1000)
        self.assertEqual(g.paddle_x, self.b.PADDLE_W / 2)
        g.turn(abs=1.0)
        for i in range(60):
            g.update(i / 30)
        self.assertAlmostEqual(g.paddle_x, self.b.W - self.b.PADDLE_W / 2, delta=1)

    def test_frame_draws(self):
        img = self.g.frame({"bypass": True})
        self.assertEqual(img.size, (320, 240))


class OtherGamesTest(unittest.TestCase):
    """Tempest, Kaboom, Snake: start, play a while, draw every state, game over saves the best score."""

    def setUp(self):
        import random
        from melon_display import gamekit, kaboom, snake, tempest
        gamekit.SCORES_DIR = tempfile.mkdtemp()
        self.kit, self.mods, self.rng = gamekit, {"tempest": tempest, "kaboom": kaboom, "snake": snake}, random.Random(5)

    def run_game(self, g, seconds, each=None):
        t = 1000.0
        for i in range(int(seconds * 30)):
            t += 1 / 30
            if each:
                each(g, i)
            g.update(t)
        return g

    def test_all_draw_in_every_state_and_theme(self):
        from melon_display import ui
        for theme in ("watermelon", "blood-melon", "synthwave-melon"):
            ui.apply_theme(theme)
            for mod in self.mods.values():
                g = mod.Game(rng=self.rng)
                self.assertEqual(g.frame({}).size, (320, 240))
                g.press()
                self.run_game(g, 2)
                self.assertEqual(g.frame({"bypass": True}).size, (320, 240))
        ui.apply_theme("watermelon")

    def test_tempest_shoots_seeds_and_moves_round_the_rind(self):
        g = self.mods["tempest"].Game(rng=self.rng)
        g.turn(d=-1)
        self.assertEqual(g.lane, 15)                              # wraps round
        g.turn(abs=0.5)
        self.assertEqual(g.lane, 8)
        g.press()
        g.seeds.append([g.lane, 0.3, 0.2, None])                  # a seed right in front of you
        self.run_game(g, 1)
        self.assertGreater(g.score, 0)
        g.seeds = [[3, 0.5, 0.1, None]]
        g.press(3)                                                # zapper
        self.assertEqual((g.seeds, g.zaps), ([], 0))

    def test_tempest_crawler_takes_a_life(self):
        g = self.mods["tempest"].Game(rng=self.rng)
        g.press()
        g.crawlers = [[float(g.lane)]]
        g.shots, g.next_fire = [], 99
        self.run_game(g, 0.2)
        self.assertEqual(g.lives, 2)

    def test_kaboom_catch_and_splat(self):
        k = self.mods["kaboom"]
        g = k.Game(rng=self.rng)
        g.press()
        g.bombs = [[g.x, k.BOWL_Y[0] - 20]]
        g.left = 5
        self.run_game(g, 0.3)
        self.assertGreaterEqual(g.score, 1)
        g.bombs = [[5, 230]]
        g.x = 300
        g.target = None
        self.run_game(g, 0.3)
        self.assertEqual((g.state, g.bowls), ("splat", 2))
        self.run_game(g, 1.5)
        self.assertEqual(g.state, "ready")

    def test_snake_eats_turns_and_dies_on_the_rind(self):
        s = self.mods["snake"]
        g = s.Game(rng=self.rng)
        hx, hy = g.body[0]
        g.food = (hx + 1, hy)
        g.press()
        self.run_game(g, 0.2)
        self.assertEqual(g.score, 10)
        g.turn(d=-1)                                              # left = up
        self.run_game(g, 0.2)
        self.assertEqual(g.dir, 3)
        self.run_game(g, 5)                                       # straight up into the rind
        self.assertEqual(g.state, "over")
        self.assertEqual(self.kit.load_best("snake"), 10)


if __name__ == "__main__":
    unittest.main()
