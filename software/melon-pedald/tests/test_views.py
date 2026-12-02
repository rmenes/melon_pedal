"""GraphicEQ knob pages: only the bands of the chosen mode are shown.

Run from software/melon-pedald:   python3 -m unittest tests/test_views.py -v
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import views                                   # noqa: E402
from melon_pedald.__main__ import Pedal                          # noqa: E402
from melon_pedald.catalog import Control, Plugin                 # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder, costs              # noqa: E402

URI = "https://github.com/melon-audio/melon-graphiceq"


def graphic_eq():
    """Same parameters, in the same order, as plugins/GraphicEQ/Source/PluginProcessor.cpp."""
    c = [Control("param", f"{URI}:mode", "Bands", 0, 2, 2, integer=True,
                 choices=[(0, "10 bands"), (1, "31 bands"), (2, "7 bands (GE-7)")]),
         Control("param", f"{URI}:precise", "Precise mode", 0, 1, 1, toggled=True),
         Control("param", f"{URI}:output", "Output gain", -24, 12, 0, unit="dB")]
    for n in (10, 31, 7):
        r = 15 if n == 7 else 12
        c += [Control("param", f"{URI}:b{n}_{i}", f"{n}b band {i}", -r, r, 0, unit="dB") for i in range(n)]
        if n == 7:
            c.append(Control("param", f"{URI}:level7", "7b Level", -r, r, 0, unit="dB"))
    return Plugin(URI, "Melon GraphicEQ", "/fake", ["in_1", "in_2"], ["out_1", "out_2"], c)


def ids(pages):
    return [[c.short_id if c else None for c in pg] for pg in pages]


class GraphicEqPagesTest(unittest.TestCase):
    def setUp(self):
        self.eq = graphic_eq()
        tmp = tempfile.mkdtemp()
        self.pedal = Pedal(Recorder(), [self.eq], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=True, port=59999), PresetStore(os.path.join(tmp, "p.json")), costs(COSTS))
        self.pedal.load(0)

    def set_mode(self, idx):
        self.pedal.values[self.eq.control("mode").key] = idx

    def test_seven_bands_three_pages(self):
        p = self.pedal
        self.assertEqual(ids(p.layout()), [["b7_0", "b7_1", "b7_2", "b7_3"],
                                           ["b7_4", "b7_5", "b7_6", "level7"],
                                           ["mode", "precise", "output", None]])

    def test_ten_and_thirty_one(self):
        self.set_mode(0)
        self.assertEqual(self.pedal.pages, 4)
        self.assertEqual(ids(self.pedal.layout())[2], ["b10_8", "b10_9", None, None])
        self.set_mode(1)
        self.assertEqual(self.pedal.pages, 9)
        self.assertEqual([c.short_id for c in views.bands(self.eq, self.pedal.values)], [f"b31_{i}" for i in range(31)])

    def test_mode_knob_relayouts_and_follows_the_control(self):
        p = self.pedal
        p.page = 2                                     # settings page, mode on knob A
        p.picked[0] = True
        p.turn(0, 5)                                   # bottom of the knob -> first choice: 10 bands
        self.assertEqual(p.pages, 4)
        self.assertEqual(p.page, 3)                    # still on the page with "Bands"
        self.assertEqual(p.page_controls()[0].short_id, "mode")

    def test_app_gets_layout_and_mode_change(self):
        hub = RemoteHub(port=0)
        hub.pedal = self.pedal
        st = hub.msg_state()
        names = [c.short_id for c in self.eq.controls]
        self.assertEqual([[names[i] if i >= 0 else None for i in pg] for pg in st["layout"]],
                         ids(self.pedal.layout()))
        self.assertEqual([names[i] for i in st["bands"]], [f"b7_{i}" for i in range(7)])
        sent = []

        class C:
            def send(self, msg):
                sent.append(msg)
        hub._handle(C(), json.dumps({"op": "set", "i": 0, "v": 1, "gen": hub.gen}).encode())
        self.assertEqual(self.pedal.pages, 9)
        self.assertEqual(len(hub.msg_state()["layout"]), 9)
        self.assertFalse(any(x.get("ev") == "error" for x in sent), sent)

    def test_app_edit_on_another_page_moves_the_lcd(self):
        from melon_pedald.remote import _HubDisplay
        p = self.pedal
        lcd = []
        p.display._send = lambda m: lcd.append(m)
        hub = RemoteHub(port=0)
        hub.pedal = p
        p.display = _HubDisplay(p.display, hub)

        class C:
            def send(self, msg):
                pass
        i = self.eq.controls.index(self.eq.control("b7_5"))           # page 2, knob B
        hub._handle(C(), json.dumps({"op": "set", "i": i, "v": 3.0, "gen": hub.gen}).encode())
        self.assertEqual(p.page, 1)
        self.assertTrue(any(m.get("op") == "update" and m["graph"]["values"][5] == 3.0 for m in lcd))
        self.assertTrue(any(m.get("op") == "param" and m["index"] == 1 and m["popup"] for m in lcd))

    def test_other_plugins_unchanged(self):
        plain = Plugin("x", "Melon X", "/f", [], [], [Control("param", "x:a", "A", 0, 1, 0)] * 5)
        self.assertIsNone(views.pages(plain, {}))


if __name__ == "__main__":
    unittest.main()
