"""Plugin families (Melon, Guitarix, TAP, Poly, ...): grouping, names, chain categories, LCD browser.

Run from software/melon-pedald:   python3 -m unittest tests/test_families.py -v
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import chain as chainmod, families              # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.catalog import Control, Plugin                  # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402
from melon_pedald.remote import RemoteHub                         # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from test_chain import Recorder, costs                            # noqa: E402

GX, POLY = families.GX, families.POLY


def plugin(uri, name, n_in=1, n_out=1):
    controls = [Control("port", "level", "Level", 0.0, 1.0, 0.5)]
    return Plugin(uri, name, "/fake", [f"in_{i}" for i in range(n_in)], [f"out_{i}" for i in range(n_out)], controls)


RAW = [
    plugin(POLY + "chorus", "chorus", 1, 2),
    plugin(GX + "gxts9#ts9sim", "GxTubeScreamer"),
    plugin("https://github.com/melon-audio/melon-dirt", "Melon Dirt", 2, 2),
    plugin("http://moddevices.com/plugins/tap/echo", "TAP Stereo Echo", 2, 2),
    plugin(GX + "gx_chorus_stereo#_chorus_stereo", "GxChorus-Stereo", 2, 2),
    plugin("http://gareus.org/oss/lv2/testsignal", "Test Signal Generator", 0, 1),
    plugin("https://chrisarndt.de/plugins/ykchorus", "YK Chorus", 2, 2),
    plugin("https://github.com/melon-audio/melon-chorus", "Melon Chorus", 2, 2),
    plugin(families.INF + "cheapdist", "the infamous cheap distortion"),
]


class FamiliesTest(unittest.TestCase):
    def setUp(self):
        self.plugins = families.prepare([Plugin(**{k: getattr(p, k) for k in p.__dataclass_fields__}) for p in RAW])

    def test_family_of_uri(self):
        self.assertEqual(families.family("https://github.com/melon-audio/melon-nam"), "melon")
        self.assertEqual(families.family(GX + "gx_muff_#_muff_"), "guitarix")
        self.assertEqual(families.family("http://moddevices.com/plugins/tap/doubler"), "tap")
        self.assertEqual(families.family(POLY + "vibrato"), "poly")
        self.assertEqual(families.family(families.INF + "bentdelay"), "infamous")
        self.assertEqual(families.family("https://chrisarndt.de/plugins/ykchorus"), "other")

    def test_prepare_sorts_by_family_names_and_drops_generators(self):
        self.assertEqual([p.name for p in self.plugins],
                         ["Melon Chorus", "Melon Dirt", "Gx Chorus Stereo", "Gx Tube Screamer", "TAP Stereo Echo",
                          "Poly Chorus", "Infamous Cheap Dist", "YK Chorus"])
        self.assertEqual(families.groups(self.plugins),
                         [("melon", 0, 2), ("guitarix", 2, 2), ("tap", 4, 1), ("poly", 5, 1), ("infamous", 6, 1),
                          ("other", 7, 1)])

    def test_chain_categories(self):
        cat = {p.name: chainmod.category(p) for p in self.plugins}
        self.assertEqual(cat["Gx Tube Screamer"], "drive")
        self.assertEqual(cat["TAP Stereo Echo"], "delay")
        self.assertEqual(cat["Poly Chorus"], "mod")
        self.assertEqual(cat["Melon Dirt"], "drive")
        self.assertLess(chainmod.rank("filter"), chainmod.rank("drive"))
        self.assertEqual(chainmod.CATEGORY_LABEL["filter"], "WAH")

    def test_every_third_party_category_is_known(self):
        for uri, (name, cat) in families.THIRD_PARTY.items():
            self.assertIn(cat, chainmod.CATEGORY_ORDER + ["other"], name)
            self.assertNotEqual(families.family(uri), "melon", name)


class DebianGuitarixTest(unittest.TestCase):
    """Plugins from the guitarix-lv2 package and others not in the tables."""

    def test_hidden_tuner_and_tidy_names(self):
        raw = [plugin(GX + "gxtuner#tuner", "GxTuner"), plugin(GX + "gx_aclipper_#_aclipper_", "GxRat"),
               plugin(GX + "gx_new_#_thing_", "Gxroom_newThing"), plugin("http://example.org/x", "lower_case fx")]
        out = families.prepare(raw)
        self.assertEqual([p.name for p in out], ["Gx Rat", "Gx Room New Thing", "Lower Case Fx"])
        self.assertEqual(chainmod.category(out[0]), "drive")

    def test_lv2_class_is_the_fallback_category(self):
        p = plugin(GX + "gx_unknown_#_x_", "GxUnknown")
        self.assertEqual(chainmod.category(p), "other")
        p.classes = ["http://lv2plug.in/ns/lv2core#ReverbPlugin"]
        self.assertEqual(chainmod.category(p), "reverb")
        amp = plugin(GX + "gx_amp#GUITARIX", "GxAmplifier-X")
        self.assertEqual(chainmod.category(amp), "amp")


class BrowserTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.plugins = families.prepare([Plugin(**{k: getattr(p, k) for k in p.__dataclass_fields__}) for p in RAW])
        self.pedal = Pedal(Recorder(), self.plugins, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=True, port=59999), PresetStore(os.path.join(self.tmp, "p.json")),
                           costs({}))
        self.pedal.load(1)                                        # Melon Dirt
        p = self.pedal
        p.mode, p.tab, p.sel = "browse", "plugins", p.idx

    def test_knob_b_picks_family_knob_a_moves_inside(self):
        p = self.pedal
        p.menu_turn(1, 127)                                       # last family: Other
        self.assertEqual(p.plugins[p.sel].name, "YK Chorus")
        p.menu_turn(1, int(128 * 1.5 / 6))                        # 2nd family: Guitarix, its first plugin
        self.assertEqual(p.plugins[p.sel].name, "Gx Chorus Stereo")
        p.menu_turn(0, 127)                                       # A at the end: last Guitarix plugin, not TAP
        self.assertEqual(p.plugins[p.sel].name, "Gx Tube Screamer")
        p.menu_turn(0, 0)
        self.assertEqual(p.plugins[p.sel].name, "Gx Chorus Stereo")

    def test_lcd_list_shows_one_family(self):
        p, sent = self.pedal, []
        p.display._send = sent.append
        p.sel = 3                                                 # Gx Tube Screamer
        p.display.browser(p)
        lst = sent[-1]["list"]
        self.assertTrue(lst["title"].startswith("Guitarix"))
        self.assertEqual([r["name"] for r in lst["rows"]], ["Gx Chorus Stereo", "Gx Tube Screamer"])
        self.assertEqual(lst["selected"], 1)
        self.assertEqual([r["meta"] for r in lst["rows"]], ["MOD", "DRIVE"])
        json.dumps(sent[-1])

    def test_app_gets_families(self):
        hub = RemoteHub.__new__(RemoteHub)
        hub.pedal = self.pedal
        msg = hub.msg_plugins()
        self.assertEqual([f["id"] for f in msg["families"]], ["melon", "guitarix", "tap", "poly", "infamous", "other"])
        e = next(x for x in msg["list"] if x["name"] == "Poly Chorus")
        self.assertEqual((e["fam"], e["fam_label"], e["cat"]), ("poly", "Poly", "mod"))


if __name__ == "__main__":
    unittest.main()
