"""The HDMI tab (hdmi.py): only there when Melon Desktop is installed, needs a monitor, starts and stops the
service, and tells when the desktop did not come up. systemctl and /sys are stand-ins.

Run from software/melon-pedald:   python3 -m unittest tests/test_hdmi.py -v
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from melon_pedald import hdmi                                     # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402
from test_chain import COSTS, IDX, PLUGINS, Recorder, costs       # noqa: E402


class HdmiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.unit = os.path.join(self.tmp, hdmi.UNIT)
        open(self.unit, "w").close()
        self.calls, self.active, self.crashes, self.refused = [], False, False, ""
        for name, value in (("UNIT_FILE", self.unit), ("DRM", self.tmp), ("CONFIRM", 0.01),
                            ("_systemctl", self.systemctl)):
            m = mock.patch.object(hdmi, name, value)
            m.start()
            self.addCleanup(m.stop)
        self.port("card1-HDMI-A-1", "disconnected")
        p = self.pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                               Display(enabled=True, port=59999), PresetStore(os.path.join(self.tmp, "p.json")),
                               costs(COSTS))
        p.load(IDX["Dirt"])
        self.sent = []
        p.display._send = self.sent.append

    def port(self, name, status, modes=""):
        os.makedirs(os.path.join(self.tmp, name), exist_ok=True)
        for f, text in (("status", status + "\n"), ("modes", modes)):
            with open(os.path.join(self.tmp, name, f), "w") as fh:
                fh.write(text)

    def systemctl(self, *args):
        if args[0] == "show":
            return True, "active" if self.active else "inactive"
        self.calls.append(args)
        if self.refused:
            return False, self.refused
        self.active = args[0] == "start" and not self.crashes
        return True, ""

    def open_tab(self):
        p = self.pedal
        p.open_browser()
        for _ in range(8):
            if p.tab == "hdmi":
                return
            p.menu_press(1)
        self.fail("no HDMI tab")

    def wait(self, what, seconds=3):
        end = time.time() + seconds
        while time.time() < end:
            with self.pedal.lock:
                if what():
                    return
            time.sleep(0.01)
        self.fail("timed out")

    def last_list(self):
        return next(m["list"] for m in reversed(self.sent) if m.get("screen") == "list")

    def notices(self):
        return [m["text"] for m in self.sent if m.get("op") == "notice"]

    def test_tab_only_when_installed(self):
        self.open_tab()
        self.pedal.menu_press(1)
        self.assertEqual(self.pedal.tab, "presets")
        self.pedal.switch_tab(-1)                                 # the game controller's "previous tab"
        self.assertEqual(self.pedal.tab, "hdmi")
        self.pedal.switch_tab(-1)
        self.assertEqual(self.pedal.tab, "games")
        os.remove(self.unit)
        self.pedal.menu_press(1)
        self.assertEqual(self.pedal.tab, "presets")
        self.pedal.switch_tab(-1)
        self.assertEqual(self.pedal.tab, "games")

    def test_nothing_starts_without_a_monitor(self):
        self.open_tab()
        self.pedal.menu_press(3)
        self.assertEqual(self.calls, [])
        self.assertTrue(self.notices())
        self.assertEqual(self.last_list()["rows"][1]["meta"], "not connected")

    def test_plugging_in_shows_up_but_starts_nothing(self):
        self.open_tab()
        self.port("card1-HDMI-A-1", "connected", "1920x1080\n1280x720\n")
        self.wait(lambda: self.last_list()["rows"][1]["meta"] == "1920x1080")
        self.assertEqual(self.calls, [])

    def test_start_and_stop(self):
        self.port("card1-HDMI-A-1", "connected", "1920x1080\n")
        self.open_tab()
        self.pedal.menu_press(3)
        self.pedal.menu_press(3)                                  # pressed again while it starts: ignored
        self.wait(lambda: self.pedal.hdmi.state() == "on")
        self.assertEqual(self.calls, [("start", hdmi.UNIT)])
        self.assertEqual(self.last_list()["rows"][0]["name"], "Stop desktop")
        self.assertEqual(self.pedal.mode, "browse")
        self.pedal.menu_press(0)                                  # back to playing: the desktop stays
        self.assertEqual((self.pedal.mode, self.active), ("play", True))
        self.open_tab()
        self.port("card1-HDMI-A-1", "disconnected")               # can be stopped without the monitor too
        self.pedal.menu_press(3)
        self.wait(lambda: self.pedal.hdmi.state() == "off")
        self.assertEqual(self.calls[1:], [("stop", hdmi.UNIT)])

    def test_the_monitor_row_does_nothing(self):
        self.port("card1-HDMI-A-1", "connected")
        self.open_tab()
        self.pedal.sel = 1
        self.pedal.menu_press(3)
        self.assertEqual(self.calls, [])

    def test_closed_from_the_desktop_itself(self):
        self.port("card1-HDMI-A-1", "connected")
        self.active = True
        self.open_tab()
        self.assertEqual(self.last_list()["rows"][0]["name"], "Stop desktop")
        self.active = False
        self.wait(lambda: self.last_list()["rows"][0]["name"] == "Start desktop")

    def test_a_start_that_fails_says_so(self):
        self.port("card1-HDMI-A-1", "connected")
        self.open_tab()
        self.crashes = True
        self.pedal.menu_press(3)
        self.wait(lambda: self.pedal.hdmi.state() == "failed")
        self.crashes, self.refused = False, "Access denied"
        self.pedal.menu_press(3)
        self.wait(lambda: any("Access denied" in n for n in self.notices()))


if __name__ == "__main__":
    unittest.main()
