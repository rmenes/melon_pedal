"""Plugin families (Melon, Guitarix, TAP, Poly, ...): grouping, names, chain categories, LCD browser.

Run from software/melon-pedald:   python3 -m unittest tests/test_families.py -v
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import catalog, chain as chainmod, families, library   # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.catalog import Control, Plugin                  # noqa: E402
from melon_pedald.display import Display                          # noqa: E402
from melon_pedald.plugin_presets import PluginPresets             # noqa: E402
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

    def test_prepare_sorts_by_family_type_name_and_drops_generators(self):
        self.assertEqual([p.name for p in self.plugins],
                         ["Melon Dirt", "Melon Chorus", "Gx Tube Screamer", "Gx Chorus Stereo", "TAP Stereo Echo",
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


class NewPacksTest(unittest.TestCase):
    """ToobAmp and GxPlugins.lv2."""

    def test_families_and_types(self):
        sun = plugin(GX + "gx_SunFace_#_SunFace_", "GxSunFace")
        slow = plugin(GX + "gx_slowgear_#_slowgear_", "GxSlowGear")
        nam = plugin(families.TOOB + "nam", "TooB Neural Amp Modeler")
        looper = plugin(families.TOOB + "looper-four", "TooB 4Looper (stereo)", 2, 2)
        out = families.prepare([nam, looper, sun, slow])
        self.assertEqual([(p.family, p.name, chainmod.category(p)) for p in out],
                         [("guitarix", "Gx Slow Gear", "dynamics"), ("gxplugins", "Gx Sun Face", "fuzz"),
                          ("toob", "TooB NAM", "amp")])              # the looper crashes mod-host: never offered

    def test_every_bundle_of_the_repo_is_named_and_placed(self):
        folder = os.path.join(os.path.dirname(__file__), "..", "..", "..", "other_lv2")
        found = families.prepare(catalog.scan([folder]))
        self.assertEqual([p.name for p in found if p.uri not in families.THIRD_PARTY], [])
        self.assertEqual(sum(p.family == "gxplugins" for p in found), len(families.GXPLUGINS))


TTL = """@prefix lv2: <http://lv2plug.in/ns/lv2core#> . @prefix doap: <http://usefulinc.com/ns/doap#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix atom: <http://lv2plug.in/ns/ext/atom#> . @prefix patch: <http://lv2plug.in/ns/ext/patch#> .
@prefix mod: <http://moddevices.com/ns/mod#> .
<%(uri)s#impulseFile> a lv2:Parameter ; rdfs:label "IR" ; mod:fileTypes "ir,wav,flac" ; rdfs:range atom:Path .
<%(uri)s> a lv2:Plugin ; doap:name "%(name)s" ; patch:writable <%(uri)s#impulseFile> ;
  lv2:port [ a lv2:AudioPort , lv2:InputPort ; lv2:index 0 ; lv2:symbol "in" ] ,
    [ a lv2:AudioPort , lv2:OutputPort ; lv2:index 1 ; lv2:symbol "out" ] ,
    [ a lv2:ControlPort , lv2:InputPort ; lv2:index 2 ; lv2:symbol "%(knob)s" ; lv2:name "%(knob)s" ;
      lv2:minimum -40 ; lv2:maximum 20 ; lv2:default -50 ; lv2:scalePoint [ rdfs:label "-INF" ; rdf:value -40 ] ] ,
    [ a lv2:ControlPort , lv2:InputPort ; lv2:index 3 ; lv2:symbol "mode" ; lv2:name "Mode" ;
      lv2:minimum 0 ; lv2:maximum 1 ; lv2:default 0 ;
      lv2:scalePoint [ rdfs:label "Raw" ; rdf:value 0 ] , [ rdfs:label "Fine" ; rdf:value 1 ] ] .
"""


class FileControlTest(unittest.TestCase):
    """Bundles like ToobAmp's: many plugins in one folder, and controls that take a file."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        lv2 = os.path.join(self.tmp, "lv2", "two.lv2")
        os.makedirs(lv2)
        self.cab = families.TOOB + "cab-ir"
        for f, uri, name, knob in (("a", self.cab, "Cab", "vol"), ("b", families.TOOB + "x", "X", "gain")):
            with open(os.path.join(lv2, f + ".ttl"), "w") as out:
                out.write(TTL % {"uri": uri, "name": name, "knob": knob})
        open(os.path.join(lv2, "manifest.ttl"), "w").close()
        self.plugins = families.prepare(catalog.scan([os.path.join(self.tmp, "lv2")]))
        for f in ("TooB Cab/Vintage US 001.wav", "My Cabs/V30 é.wav"):
            p = os.path.join(self.tmp, "IR", f)
            os.makedirs(os.path.dirname(p))
            open(p, "w").close()
        self.root = library.Library(library.Path(self.tmp) / "IR", library.IR_EXTS)
        self.root.refresh()

    def pedal(self):
        p = Pedal(Recorder(), self.plugins, ["system:capture_1"], ["system:playback_1"], Display(enabled=False),
                  PresetStore(os.path.join(self.tmp, "p.json")), costs({}))
        p.libs["IR"] = self.root
        p.load(next(i for i, pl in enumerate(self.plugins) if pl.uri == self.cab))
        return p

    def test_ports_of_two_files_stay_apart(self):
        for p, knob in zip(sorted(self.plugins, key=lambda p: p.name), ("vol", "gain")):
            self.assertEqual((p.audio_in, p.audio_out), (["in"], ["out"]))
            self.assertEqual([c.short_id for c in p.controls], ["impulseFile", knob, "mode"])

    def test_one_named_spot_is_still_a_knob(self):
        c = self.plugins[0].controls[1]
        self.assertFalse(c.discrete)
        self.assertEqual((c.default, c.format(-40.0), c.format(3.0)), (-40.0, "-INF", "3.00"))
        self.assertEqual([lab for _, lab in self.plugins[0].controls[2].choices], ["Raw", "Fine"])

    def test_file_goes_to_the_plugin_as_a_path(self):
        p = self.pedal()
        c = p.plugin.controls[0]
        self.assertEqual(c.label, "IR 1")
        ir = os.path.join(self.tmp, "IR")
        self.assertIn(f'patch_set 0 {c.key} "{ir}/TooB Cab/Vintage US 001.wav"', p.engine.log)      # silent without one
        p.set_file(c, "My Cabs/V30 é.wav")
        self.assertEqual(p.engine.log[-1], f'patch_set 0 {c.key} "{ir}/My Cabs/V30 é.wav"')
        self.assertEqual(p.lib_text(c, p.values[c.key]), "V30 é")

    def test_none_is_kept(self):
        p = self.pedal()
        c = p.plugin.controls[0]
        p.set_file(c, None)
        files = dict(p.block.files)
        p.engine.log.clear()
        p._load_block(p.block, p.plugin, dict(p.values), files)
        self.assertEqual([x for x in p.engine.log if c.key in x], [f'patch_set 0 {c.key} ""'])

    def test_plugin_preset_keeps_the_file(self):
        p = self.pedal()
        c = p.plugin.controls[0]
        store, libs = PluginPresets(os.path.join(self.tmp, "pp")), {c.short_id: self.root}
        path = store.save(p.plugin, "Mine", p.values, {c.key: "My Cabs/V30 é.wav"}, libs)
        self.assertEqual(store.read(p.plugin, {"file": path}, libs)[1], {c.key: "My Cabs/V30 é.wav"})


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
        self.pedal.load(0)                                        # Melon Dirt
        p = self.pedal
        p.mode, p.tab, p.sel = "browse", "plugins", p.idx

    def test_knob_b_picks_family_knob_a_moves_inside(self):
        p = self.pedal
        p.menu_turn(1, 127)                                       # last family: Other
        self.assertEqual(p.plugins[p.sel].name, "YK Chorus")
        p.menu_turn(1, int(128 * 1.5 / 6))                        # 2nd family: Guitarix, its first plugin
        self.assertEqual(p.plugins[p.sel].name, "Gx Tube Screamer")
        p.menu_turn(0, 127)                                       # A at the end: last Guitarix plugin, not TAP
        self.assertEqual(p.plugins[p.sel].name, "Gx Chorus Stereo")
        p.menu_turn(0, 0)
        self.assertEqual(p.plugins[p.sel].name, "Gx Tube Screamer")

    def test_knob_c_picks_type(self):
        p = self.pedal
        p.sel = 2                                                 # Gx Tube Screamer (drive)
        p.menu_turn(2, 127)
        self.assertEqual(p.plugins[p.sel].name, "Gx Chorus Stereo")
        p.menu_turn(2, 0)
        self.assertEqual(p.plugins[p.sel].name, "Gx Tube Screamer")

    def test_encoders_step_families_and_types(self):
        p = self.pedal
        p.step(1, 1)
        self.assertEqual(p.plugins[p.sel].name, "Gx Tube Screamer")
        p.step(2, 1)
        self.assertEqual(p.plugins[p.sel].name, "Gx Chorus Stereo")
        p.step(2, 1)                                              # wraps inside the family
        self.assertEqual(p.plugins[p.sel].name, "Gx Tube Screamer")
        p.step(1, -1)
        self.assertEqual(p.plugins[p.sel].name, "Melon Dirt")

    def test_lcd_list_shows_one_family(self):
        p, sent = self.pedal, []
        p.display._send = sent.append
        p.sel = 3                                                 # Gx Chorus Stereo
        p.display.browser(p)
        lst = sent[-1]["list"]
        self.assertTrue(lst["title"].startswith("Guitarix"))
        self.assertEqual([r["name"] for r in lst["rows"]], ["Gx Tube Screamer", "Gx Chorus Stereo"])
        self.assertEqual(lst["selected"], 1)
        self.assertEqual([r["meta"] for r in lst["rows"]], ["DRIVE", "MOD"])
        self.assertEqual(lst["right"], "MOD 1/1")
        json.dumps(sent[-1])

    def test_app_gets_families(self):
        hub = RemoteHub.__new__(RemoteHub)
        hub.pedal = self.pedal
        msg = hub.msg_plugins()
        self.assertEqual([f["id"] for f in msg["families"]], ["melon", "guitarix", "tap", "poly", "infamous", "other"])
        e = next(x for x in msg["list"] if x["name"] == "Poly Chorus")
        self.assertEqual((e["fam"], e["fam_label"], e["cat"]), ("poly", "Poly", "mod"))
        self.assertEqual(e["type"], "Modulation")
        self.assertLess(msg["types"].index("fuzz"), msg["types"].index("drive"))


if __name__ == "__main__":
    unittest.main()
