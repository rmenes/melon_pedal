"""Game controller (gamepad.py): fake pad events through the real pedal logic. No device needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_gamepad.py -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from melon_pedald import gamepad as gp                            # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402
from test_chain import COSTS, IDX, PLUGINS, Recorder, costs       # noqa: E402

PROC = """I: Bus=0003 Vendor=045e Product=028e Version=0114
N: Name="Microsoft X-Box 360 pad"
H: Handlers=event7 js0
B: EV=20000b
B: KEY=7cdb000000000000 0 0 0 0

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech USB Receiver"
H: Handlers=sysrq kbd event3
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe
"""


class GamepadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        p = self.pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                               Display(enabled=True, port=59999), PresetStore(os.path.join(self.tmp, "p.json")),
                               costs(COSTS))
        p.load(IDX["Dirt"])
        self.sent = []
        p.display._send = self.sent.append
        self.pad = gp.Gamepad(p, call=lambda fn, *a: fn(*a), finder=lambda: [])

    def key(self, code):
        self.pad.event(gp.EV_KEY, code, 1)
        self.pad.event(gp.EV_KEY, code, 0)

    def hat(self, x=0, y=0):
        self.pad.event(gp.EV_ABS, gp.ABS_HAT0X, x)
        self.pad.event(gp.EV_ABS, gp.ABS_HAT0Y, y)
        self.pad.event(gp.EV_ABS, gp.ABS_HAT0X, 0)
        self.pad.event(gp.EV_ABS, gp.ABS_HAT0Y, 0)

    def test_finds_the_pad_not_the_keyboard(self):
        path = os.path.join(self.tmp, "devices")
        with open(path, "w") as f:
            f.write(PROC)
        self.assertEqual(gp.find_pads(path), [("/dev/input/event7", "Microsoft X-Box 360 pad")])

    def test_play_buttons(self):
        p = self.pedal
        self.key(gp.BTN_B)
        self.assertTrue(p.bypassed)
        self.key(gp.BTN_B)
        self.assertFalse(p.bypassed)
        self.key(gp.BTN_A)                                        # selected block off
        self.assertFalse(p.block.on)
        p.add_block(IDX["Chorus"])
        self.assertEqual(p.cur, 1)
        self.hat(y=-1)                                            # D-pad up: previous block
        self.assertEqual(p.cur, 0)
        self.key(gp.BTN_START)
        self.assertEqual(p.mode, "browse")
        self.key(gp.BTN_HOME)
        self.assertEqual(p.mode, "play")

    def test_dpad_steps_through_saved_presets(self):
        p = self.pedal
        p.save_preset(0, "One")
        p.add_block(IDX["Chorus"])
        p.save_preset(3, "Two")
        p.load_preset(0)
        self.hat(x=1)
        self.assertEqual(p.slot, 3)
        self.hat(x=1)                                             # wraps round
        self.assertEqual(p.slot, 0)
        self.hat(x=-1)
        self.assertEqual(p.slot, 3)

    def test_stick_turns_parameter_1(self):
        p = self.pedal
        c = p.page_controls()[0]
        before = p.values[c.key]
        self.pad.event(gp.EV_ABS, gp.ABS_Y, -32768)              # left stick full up
        for i in range(15):
            self.pad.tick(i / 30, 1 / 30)
        self.assertGreater(p.values[c.key], before)
        self.pad.event(gp.EV_ABS, gp.ABS_Y, 0)
        v = p.values[c.key]
        self.pad.tick(1.0, 1 / 30)
        self.assertEqual(p.values[c.key], v)                      # centred: nothing moves (dead zone)

    def test_browser_navigation(self):
        p = self.pedal
        self.key(gp.BTN_START)
        self.assertEqual(p.tab, "presets")
        self.hat(y=1)
        self.assertEqual(p.sel, 1)
        self.key(gp.BTN_LB)                                       # previous tab: games
        self.assertEqual(p.tab, "games")
        self.key(gp.BTN_RB)
        self.assertEqual(p.tab, "presets")
        self.key(gp.BTN_LB)
        self.hat(y=1)                                             # Tempest
        self.key(gp.BTN_A)
        self.assertEqual(p.mode, "game")
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "start", "game": "tempest"})

    def test_games(self):
        p = self.pedal
        p.enter_game("snake")
        self.pad.event(gp.EV_ABS, gp.ABS_HAT0X, 1)
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "pad", "x": 1.0, "y": 0.0})
        self.pad.event(gp.EV_ABS, gp.ABS_HAT0X, 0)
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "pad", "x": 0.0, "y": 0.0})
        self.key(gp.BTN_A)
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "press", "k": 3, "btn": "a"})
        self.key(gp.BTN_START)
        self.assertEqual(self.sent[-1], {"op": "game", "cmd": "press", "k": 1})
        self.key(gp.BTN_SELECT)
        self.assertEqual(p.mode, "play")

    def test_connect_shows_pad_in_header(self):
        self.pad.connected("8BitDo Ultimate C")
        self.assertEqual(self.sent[-1], {"op": "update", "pad": True})
        import json
        d = self.pedal.display
        del d._send                                               # the real sender, onto a fake socket
        out = []
        d.sock = type("Sock", (), {"sendto": lambda self, data, addr: out.append(json.loads(data))})()
        self.pedal.show_page()
        page = [m for m in out if m.get("screen") == "play"][-1]
        self.assertTrue(page["pad"])                              # every full update carries it


class GamePadInGamesTest(unittest.TestCase):
    """melon-display side: held direction moves the paddle, Snake steers by direction."""

    def setUp(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "melon-display"))
        from melon_display import gamekit
        gamekit.SCORES_DIR = tempfile.mkdtemp()

    def test_snake_steers_by_direction(self):
        from melon_display import snake
        g = snake.Game()
        g.pad(0, -1)                                              # up: starts and turns
        self.assertEqual(g.state, "play")
        g.step()
        self.assertEqual(g.dir, 3)
        g.pad(0, 1)                                               # straight back: ignored
        g.step()
        self.assertEqual(g.dir, 3)
        g.pad(-1, 0)
        g.step()
        self.assertEqual(g.dir, 2)

    def test_screen_moves_breakout_paddle_while_held(self):
        from melon_display.__main__ import Screen

        class Sink:
            def show(self, img):
                pass
        s = Screen(Sink(), boot_animation=False)
        s.apply({"op": "game", "cmd": "start", "game": "breakout"})
        x0 = s.game.paddle_x
        s.apply({"op": "game", "cmd": "pad", "x": 1.0, "y": 0.0})
        import time
        for _ in range(10):
            s.tick()
            time.sleep(0.02)
        self.assertGreater(s.game.paddle_x, x0 + 20)
        s.apply({"op": "game", "cmd": "press", "k": 3, "btn": "a"})   # A launches...
        self.assertEqual(s.game.state, "play")
        s.apply({"op": "game", "cmd": "press", "k": 3, "btn": "a"})   # ...but doesn't pause
        self.assertEqual(s.game.state, "play")


if __name__ == "__main__":
    unittest.main()
