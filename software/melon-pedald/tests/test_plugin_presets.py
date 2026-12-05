"""Plugin presets (one block), like the preset row of Melon Plugins on the computer.

Run from software/melon-pedald:   python3 -m unittest tests/test_plugin_presets.py -v
"""
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import plugin_presets                          # noqa: E402
from melon_pedald.__main__ import ChainError, Pedal              # noqa: E402
from melon_pedald.catalog import Control, Plugin                 # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder, costs              # noqa: E402

URI = "https://github.com/melon-audio/melon-monolithicsynthesis"
MODES = ["LEAD", "PAD", "STRING", "BELL", "ORGAN", "BASS", "DUAL", "SWEEP", "NOISE", "SFX", "SEQ", "ARPEGGIO"]


def synth():
    """Same controls as plugins/MonolithicSynthesis (bypass is hidden by the catalog)."""
    def k(i):
        return f"{URI}:{i}"
    c = [Control("param", k("mode"), "Mode", 0, 11, 0, choices=[(float(i), m) for i, m in enumerate(MODES)]),
         Control("param", k("sound"), "Sound", 0, 5, 0, choices=[(float(i), str(i + 1)) for i in range(6)]),
         Control("param", k("param1"), "Param 1", 0, 100, 50),
         Control("param", k("param2"), "Param 2", 0, 100, 50),
         Control("param", k("param3"), "Param 3", 0, 100, 50),
         Control("param", k("effect"), "Effect Level", -40, 6, 0),
         Control("param", k("mix"), "Mix", 0, 100, 100),
         Control("param", k("sensitivity"), "Sensitivity", 0, 100, 60),
         Control("param", k("octave"), "Octave", 0, 4, 2, choices=[(0., "-2"), (1., "-1"), (2., "0"), (3., "+1"), (4., "+2")]),
         Control("param", k("snap"), "Pitch Snap", 0, 1, 0, toggled=True),
         Control("param", k("midi"), "MIDI In", 0, 1, 0, toggled=True),
         Control("param", k("output"), "Output gain", -24, 12, 0)]
    return Plugin(URI, "Melon Monolithic Synthesis", "/fake", ["in_1", "in_2"], ["out_1", "out_2"], c)


class PluginPresetsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        fac = os.path.join(self.tmp, "factory.json")
        with open(fac, "w") as f:
            json.dump({"Melon Monolithic Synthesis": [
                {"name": "Saw Lead", "values": {"mode": 0, "sound": 0, "param1": 55, "param3": 55}},
                {"name": "Pad Under Guitar", "values": {"mode": 1, "sound": 0, "param1": 60, "mix": 45}}]}, f)
        self.store = plugin_presets.PluginPresets(root=os.path.join(self.tmp, "Presets"), factory_path=fac)
        self.pl = synth()
        self.pedal = Pedal(Recorder(), [self.pl], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=False), PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS),
                           plugin_presets_store=self.store)
        self.pedal.load(0)

    def v(self, sid):
        return self.pedal.values[self.pl.control(sid).key]

    def test_all_synth_controls_on_pages(self):
        shown = [c.short_id for pg in self.pedal.layout() for c in pg if c]
        self.assertEqual(shown, [c.short_id for c in self.pl.controls])
        self.assertEqual(self.pedal.pages, 3)

    def test_factory_list_and_load(self):
        names = [e["name"] for e in self.pedal.pp_entries()]
        self.assertEqual(names, ["Default", "Saw Lead", "Pad Under Guitar"])
        self.pedal.values[self.pl.control("sensitivity").key] = 90.0
        self.pedal.load_plugin_preset(2)
        self.assertEqual((self.v("mode"), self.v("param1"), self.v("mix")), (1.0, 60.0, 45.0))
        self.assertEqual(self.v("sensitivity"), 60.0)          # not in the preset -> default, like the plugin
        self.assertTrue(any("melon-monolithicsynthesis:mix 45" in c for c in self.pedal.engine.log))
        self.assertEqual(self.pedal.pp_state(), (2, "Pad Under Guitar", False))
        self.pedal.turn(2, 127)                                 # knob C (Param 1) - picks up only near 60%
        self.pedal.values[self.pl.control("param1").key] = 70.0
        self.assertEqual(self.pedal.pp_label(), "Pad Under Guitar *")

    def test_user_save_is_desktop_format(self):
        self.pedal.values[self.pl.control("mode").key] = 3.0
        self.pedal.values[self.pl.control("param2").key] = 12.5
        name = self.pedal.save_plugin_preset("My Bell: 1")
        self.assertEqual(name, "My Bell 1")                     # ':' is not allowed in file names
        path = os.path.join(self.tmp, "Presets", "Melon Monolithic Synthesis", "My Bell 1.melonpreset")
        root = ET.parse(path).getroot()
        self.assertEqual((root.tag, root.get("plugin"), root.get("name")),
                         ("MelonPreset", "Melon Monolithic Synthesis", "My Bell 1"))
        vals = {e.get("id"): e.get("value") for e in root.iter("PARAM")}
        self.assertEqual((vals["mode"], vals["param2"]), ("3", "12.5"))
        self.assertNotIn("bypass", vals)
        entries = self.pedal.pp_entries()
        self.assertEqual([e["name"] for e in entries][-1], "My Bell 1")
        self.pedal.load_plugin_preset(0)                        # Default
        self.assertEqual(self.v("mode"), 0.0)
        self.pedal.load_plugin_preset(3)
        self.assertEqual((self.v("mode"), self.v("param2")), (3.0, 12.5))
        with self.assertRaises(ChainError):
            self.pedal.save_plugin_preset("saw lead")             # factory name
        self.pedal.delete_plugin_preset(3)
        self.assertEqual(len(self.pedal.pp_entries()), 3)
        self.assertEqual(self.pedal.pp_state()[1], "")

    def test_reads_desktop_file(self):
        d = os.path.join(self.tmp, "Presets", "Melon Monolithic Synthesis")
        os.makedirs(d)
        with open(os.path.join(d, "From PC.melonpreset"), "w") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n<MelonPreset plugin="Melon Monolithic Synthesis" '
                    'name="From PC" version="1"><PARAM id="mode" value="10"/><PARAM id="octave" value="3"/>'
                    '<PARAM id="unknown" value="5"/><PARAM id="mix" value="250"/></MelonPreset>')
        self.pedal.load_plugin_preset(3)
        self.assertEqual((self.v("mode"), self.v("octave"), self.v("mix")), (10.0, 3.0, 100.0))   # clamped

    def test_chain_preset_keeps_block_preset_name(self):
        self.pedal.load_plugin_preset(1)
        self.pedal.save_preset(0, "Song")
        self.assertEqual(self.pedal.presets.get(0)["chain"][0]["preset"], "Saw Lead")
        self.pedal.load_plugin_preset(0)
        self.pedal.load_preset(0)
        self.assertEqual(self.pedal.pp_state(), (1, "Saw Lead", False))

    def test_lcd_browser_tab(self):
        p = self.pedal
        p.open_browser()
        p.menu_press(1)                                         # presets -> plugin presets
        self.assertEqual(p.tab, "pp")
        self.assertEqual(p.browser_rows()[0], None)             # "+ save as new"
        p.sel = 3                                               # rows: + save, Default, Saw Lead, Pad
        p.menu_press(3)                                         # load "Pad Under Guitar"
        self.assertEqual((p.mode, self.v("mode")), ("play", 1.0))
        p.open_browser()
        p.menu_press(1)
        self.assertEqual(p.sel, 3)                              # starts on the loaded preset
        p.sel = 0
        p.menu_press(3)                                         # save as new -> name editor
        self.assertEqual((p.mode, p.save_kind), ("save", "pp"))
        p.save_name = list("Pad 2".ljust(16))
        p.menu_press(3)
        self.assertEqual(p.mode, "play")
        self.assertEqual(p.pp_state()[1], "Pad 2")

    def test_remote(self):
        hub = RemoteHub(port=0)
        hub.pedal = self.pedal
        sent = []
        hub.broadcast = sent.append

        class C:
            def send(self, m):
                sent.append(m)
        m = hub.msg_pp()
        self.assertEqual([e["name"] for e in m["list"]], ["Default", "Saw Lead", "Pad Under Guitar"])
        self.assertTrue(m["list"][1]["f"])
        hub._handle(C(), json.dumps({"op": "pp_load", "gen": hub.gen, "i": 1}))
        hub._handle(C(), json.dumps({"op": "pp_save", "gen": hub.gen, "name": "Mine"}))
        last = [x for x in sent if x.get("ev") == "pp"][-1]
        self.assertEqual((last["name"], last["list"][-1]["name"], last["list"][-1]["f"]), ("Mine", "Mine", False))
        self.assertFalse([x for x in sent if x.get("ev") == "error"])


if __name__ == "__main__":
    unittest.main()
