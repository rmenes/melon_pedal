"""python3 -m unittest discover -s tests      (from software/melon-panel)

The Link tests need the simulator (tools/prepare.sh, then cmake -S sim -B sim/build && cmake --build sim/build):
the real screen program on a PC, connected through a pseudo terminal. Without it they are skipped.
"""
import copy
import json
import os
import pty
import signal
import subprocess
import sys
import tempfile
import time
import tty
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "melon-display")]

from melon_display.__main__ import SAMPLE_DRIVE, SAMPLE_EQ      # noqa: E402
from melon_display import themes                                 # noqa: E402
from melon_panel import __main__ as service                      # noqa: E402
from melon_panel.state import TOKENS, State, theme_message       # noqa: E402

SIM = os.environ.get("PANEL_SIM", os.path.join(HERE, "..", "sim", "build", "panel-sim"))


def play(**kw):
    return {"op": "update", **copy.deepcopy(SAMPLE_DRIVE), **kw}


class StateTest(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.s = State(clock=lambda: self.now, wall=lambda: self.now)
        self.s.apply(play())

    def kinds(self):
        return [m["t"] for m in self.s.pending()]

    def test_first_everything_then_nothing(self):
        self.assertEqual(self.kinds(), ["setup", "theme", "head", "play"])
        self.assertEqual(self.kinds(), [])
        self.s.forget()
        self.assertEqual(self.kinds(), ["setup", "theme", "head", "play"])

    def test_play(self):
        m = self.s.body()
        self.assertEqual((m["num"], m["name"], m["edited"], m["sub"]),
                         ("03", "Crunch Lead", True, "Melon Drive · page 1/2"))
        self.assertEqual(m["knobs"][0], {"label": "DRIVE", "text": "62", "unit": "%", "f": 0.62})
        self.assertEqual((m["knobs"][1]["text"], m["knobs"][1]["unit"]), ("4.8", "kHz"))
        self.assertEqual(m["knobs"][2]["text"], "−3.0")
        self.assertEqual(m["knobs"][3], {"label": "MODE", "text": "Asym", "unit": "2/3", "n": 3, "i": 1})

    def test_knob_sends_only_the_knob(self):
        self.s.pending()
        self.s.apply({"op": "param", "index": 0, "value": 70, "popup": True})
        self.s.apply({"op": "param", "index": 0, "value": 71, "popup": True})
        self.assertEqual(self.s.pending(), [{"t": "knob", "k": 0, "text": "71", "unit": "%", "f": 0.71, "pop": True}])

    def test_bypass_and_other_plugin_send_the_screen(self):
        self.s.pending()
        self.s.apply({"op": "update", "bypass": True})
        m = self.s.pending()
        self.assertEqual([x["t"] for x in m], ["play"])
        self.assertTrue(m[0]["bypass"])
        self.s.apply({"op": "update", **copy.deepcopy(SAMPLE_EQ), "bypass": False})
        self.assertEqual(self.s.pending()[-1]["knobs"][0]["label"], "125 HZ")

    def test_empty_tiles_and_bad_knob(self):
        self.s.apply({"op": "update", "params": [None, None]})
        self.s.apply({"op": "param", "index": 0, "value": 1})
        self.s.apply({"op": "param", "index": 9, "value": 1})
        self.assertEqual(self.s.body()["knobs"], [None] * 4)

    def test_head(self):
        self.assertEqual(self.s.head()["right"],
                         [["•", "OK"], ["MIDI", "SAGE"], ["74°", "AMBER"], ["DSP 18%", "SAGE"]])
        self.s.pending()
        self.s.apply({"op": "update", "rec_since": 90.0})
        self.assertEqual(self.s.pending()[0]["mid"], ["REC 0:10", "BYPASS"])
        self.assertEqual(self.kinds(), [])
        self.now += 1                                         # the time runs on without a message
        self.assertEqual(self.s.pending()[0]["mid"], ["REC 0:11", "BYPASS"])
        self.s.apply({"op": "clip", "where": "in"})
        self.assertEqual(self.s.pending()[0]["mid"][0], "CLIP IN")
        self.now += 2
        self.assertEqual(self.s.pending()[0]["mid"][0], "REC 0:13")

    def test_other_screens(self):
        self.s.apply({"op": "update", "screen": "list", "list": {
            "title": "Presets", "right": "BANK 1 of 5", "selected": 1,
            "rows": [{"n": "01", "name": "Clean"}, {"n": "02", "name": "Crunch", "meta": "Drive", "mark": "▶"}]}})
        self.assertEqual(self.s.body(), {"t": "card", "title": "Presets", "right": "BANK 1 of 5", "text": "Crunch",
                                         "sub": "02 · Drive"})
        self.s.apply({"op": "update", "screen": "list", "list": {"title": "x", "rows": [], "selected": 3}})
        self.assertEqual(self.s.body()["text"], "")
        self.s.apply({"op": "game", "cmd": "start"})
        self.assertEqual(self.s.body()["title"], "Games")
        self.s.apply(play())
        self.assertEqual(self.s.body()["t"], "play")

    def test_screen_saver_dims(self):
        self.s.pending()
        for state, light in (("saver", 15), ("off", 0), (None, 100)):
            self.s.apply({"op": "saver", "state": state})
            self.assertEqual(self.s.pending(), [{"t": "setup", "flip": False, "light": light}])

    def test_every_theme_has_the_colours(self):
        for key in themes.PALETTES:
            m = theme_message(key)
            for t in TOKENS:
                self.assertRegex(m[t], "^[0-9A-Fa-f]{6}$")


@unittest.skipUnless(os.path.exists(SIM), "simulator not built")
class LinkTest(unittest.TestCase):
    """The service and the real screen program, over a pseudo terminal."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.dev = os.path.join(self.dir.name, "screen")
        self.shot = os.path.join(self.dir.name, "shot.ppm")
        self.sim = None
        self.state = State()
        self.panel = service.Panel(self.state, self.dev)

    def tearDown(self):
        if self.panel.link:
            self.panel.link.close()
        self.unplug()
        self.dir.cleanup()

    def plug(self):
        master, slave = pty.openpty()
        tty.setraw(slave)
        os.symlink(os.ttyname(slave), self.dev)
        self.sim = subprocess.Popen([SIM], stdin=master, stdout=master, stderr=subprocess.PIPE,
                                    env={**os.environ, "PANEL_SHOT": self.shot})
        os.close(master)
        self.slave = slave

    def unplug(self):
        if self.sim:
            self.sim.kill()
            self.sim.wait()
            self.sim.stderr.close()
            os.close(self.slave)
            os.unlink(self.dev)
            self.sim = None

    def run_until(self, done, seconds=5):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "timed out")
            self.panel.step()
            self.panel.wait()

    def settle(self, seconds=0.3):
        end = time.monotonic() + seconds
        self.run_until(lambda: time.monotonic() > end)

    def picture(self):
        self.settle()
        self.sim.send_signal(signal.SIGUSR1)
        while b"shot" not in self.sim.stderr.readline():
            pass
        with open(self.shot, "rb") as f:
            return f.read()

    def test_same_picture_by_knob_and_by_screen(self):
        """Small updates must leave the same picture as the whole screen sent at once."""
        self.plug()
        self.state.apply(play(theme="gothic-melon"))
        self.run_until(lambda: self.panel.ready)
        first = self.picture()
        for v in range(62, 30, -1):
            self.state.apply({"op": "param", "index": 0, "value": v, "popup": False})
            self.panel.step()
            time.sleep(0.01)
        self.state.apply({"op": "param", "index": 3, "value": 2, "popup": False})
        moved = self.picture()
        self.assertNotEqual(first, moved)
        self.state.forget()
        self.assertEqual(moved, self.picture())

    def test_unplug_and_plug_again(self):
        self.plug()
        self.state.apply(play())
        self.run_until(lambda: self.panel.ready)
        first = self.picture()
        self.unplug()
        self.run_until(lambda: self.panel.link is None)
        self.settle(1.2)                               # looks for it, finds nothing, carries on
        self.plug()
        self.run_until(lambda: self.panel.ready)
        self.assertEqual(first, self.picture())

    def test_broken_line_gets_the_screen_sent_again(self):
        self.plug()
        self.state.apply(play())
        self.run_until(lambda: self.panel.ready)
        first = self.picture()
        for bad in (b'{"t":"play","name":"half\n', b"x" * 9000 + b"\n", b'{"t":"from the future"}\n',
                    b'{"t":"play","knobs":7,"name":null}\n{"t":"head","right":"x","mid":[1]}\n{"t":"card"}\nx\n'):
            self.panel.link.out += bad
            self.settle(0.2)
        self.assertEqual(first, self.picture())
        self.assertIsNone(self.sim.poll())

    def test_check(self):
        self.plug()
        self.assertEqual(service.check(self.dev, seconds=1.0), 0)


if __name__ == "__main__":
    unittest.main()
