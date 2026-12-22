"""Synth blocks played over MIDI (mda JX10 after Melon Monolithic Synthesis): ports read from the .ttl, audio and
MIDI connections, no hanging notes, lists and hints. Fake mod-host, no Pi, JACK or LV2 needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_synth.py -v
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import catalog, engine, families                # noqa: E402
from melon_pedald.__main__ import Pedal                           # noqa: E402
from melon_pedald.catalog import Control, Plugin                  # noqa: E402
from melon_pedald.chain import CATEGORY_ORDER, category           # noqa: E402
from melon_pedald.presets import PresetStore                      # noqa: E402

MONO_URI = "https://github.com/melon-audio/melon-monolithicsynthesis"
CAP, PLAY = ["system:capture_1"], ["system:playback_1", "system:playback_2"]


def effect(slug, name, n_in=2):
    return Plugin(f"https://github.com/melon-audio/melon-{slug}", name, "/fake", [f"in_{i + 1}" for i in range(n_in)],
                  ["out_1", "out_2"], [])


def monolithic(midi_out=True):
    p = effect("monolithicsynthesis", "Melon Monolithic Synthesis")
    p.midi_in = ["midi_in"]
    if midi_out:
        p.midi_out = ["midi_out"]
        p.controls = [Control("param", MONO_URI + ":midiout", "MIDI Out", 0, 2, 0,
                              choices=[(0, "Off"), (1, "Notes"), (2, "Notes + Bend")])]
    return p


def synth(name="JX10"):
    return Plugin(families.MDA + name, "MDA " + name, "/fake", [], ["left_out", "right_out"], [], midi_in=["event_in"])


class Recorder(engine.ModHost):
    def __init__(self):
        super().__init__()
        self.log = []

    def connect(self, retries=0):
        pass

    def cmd(self, text):
        self.log.append(text)
        return 0


class SynthTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(engine, "MIDI_SETTLE", 0.0)
        p.start()
        self.addCleanup(p.stop)
        self.e = Recorder()

    def load(self, *plugins):
        for i, p in enumerate(plugins):
            self.e.add(i, p)
        self.e.route(list(range(len(plugins))), CAP, PLAY)
        self.e.log.clear()

    def test_synth_plays_beside_the_signal(self):
        self.load(monolithic(), effect("cab", "Melon Cab"), synth(), effect("reverberare", "Melon Reverberare"))
        self.assertIn(("effect_0:midi_out", "effect_2:event_in"), self.e.links)
        into_reverb = sorted(l for l in self.e.links if l[1].startswith("effect_3:"))
        self.assertEqual(into_reverb, [("effect_1:out_1", "effect_3:in_1"), ("effect_1:out_2", "effect_3:in_2"),
                                       ("effect_2:left_out", "effect_3:in_1"), ("effect_2:right_out", "effect_3:in_2")])

    def test_synth_last_goes_to_the_outputs(self):
        self.load(monolithic(), synth())
        out = sorted(l for l in self.e.links if l[1] in PLAY)
        self.assertEqual(out, [("effect_0:out_1", PLAY[0]), ("effect_0:out_2", PLAY[1]),
                               ("effect_1:left_out", PLAY[0]), ("effect_1:right_out", PLAY[1])])

    def test_two_synths_and_no_sender(self):
        self.load(monolithic(), synth(), synth("Piano"))
        self.assertEqual(self.e.midi_links, {("effect_0:midi_out", "effect_1:event_in"),
                                             ("effect_0:midi_out", "effect_2:event_in")})
        self.e.route([1, 0], CAP, PLAY)              # a synth before the sender gets nothing
        self.assertEqual(self.e.midi_links, set())
        self.e = Recorder()                          # a Monolithic Synthesis from before MIDI Out
        self.load(monolithic(midi_out=False), synth())
        self.assertEqual(self.e.midi_links, set())

    def test_tuner_mute_keeps_the_notes(self):
        self.load(monolithic(), synth())
        self.e.route([0, 1], CAP, PLAY, mute=True)
        self.assertEqual({l for l in self.e.links if l[1] in PLAY}, set())
        self.assertIn(("effect_0:midi_out", "effect_1:event_in"), self.e.links)
        self.assertNotIn("bypass 0 1", self.e.log)

    def test_no_hanging_note_when_the_sender_goes(self):
        self.load(monolithic(), synth())
        self.e.remove(0)
        self.assertLess(self.e.log.index("bypass 0 1"), self.e.log.index("remove 0"))
        self.assertEqual(self.e.midi_links, set())

    def test_no_hanging_note_when_the_link_goes(self):
        self.load(monolithic(), synth())
        self.e.route([1, 0], CAP, PLAY)
        cut = self.e.log.index("disconnect effect_0:midi_out effect_1:event_in")
        self.assertLess(self.e.log.index("bypass 0 1"), cut)
        self.assertLess(cut, self.e.log.index("bypass 0 0"))         # and it plays on

    def test_bypassed_sender_stays_bypassed(self):
        self.load(monolithic(), synth())
        self.e.bypass(0, True)
        self.e.log.clear()
        self.e.route([1, 0], CAP, PLAY)
        self.assertEqual([c for c in self.e.log if c.startswith("bypass")], [])

    def test_removing_the_synth_leaves_the_sender_alone(self):
        self.load(monolithic(), synth())
        self.e.remove(1)
        self.assertEqual([c for c in self.e.log if c.startswith("bypass")], [])


class SynthListTest(unittest.TestCase):
    def test_family_type_and_hidden_effects(self):
        fx = Plugin(families.MDA + "Overdrive", "MDA Overdrive", "/fake", ["l"], ["l_out"], [])
        silent = Plugin("urn:x", "MIDI Filter", "/fake", [], [], [], midi_in=["in"], midi_out=["out"])
        ps = families.prepare([fx, silent, synth(), monolithic()])
        self.assertEqual([(p.name, p.family, category(p)) for p in ps],
                         [("Melon Monolithic Synthesis", "melon", "pitch"), ("mda JX10 Synth", "mda", "synth")])
        self.assertIn("synth", CATEGORY_ORDER)

    def test_ports_and_knobs_from_ttl(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "x.ttl"), "w", encoding="utf-8") as f:
                f.write("""@prefix atom: <http://lv2plug.in/ns/ext/atom#> .
@prefix lv2: <http://lv2plug.in/ns/lv2core#> .
@prefix midi: <http://lv2plug.in/ns/ext/midi#> .
@prefix param: <http://lv2plug.in/ns/ext/parameters#> .
@prefix patch: <http://lv2plug.in/ns/ext/patch#> .
<urn:synth> a lv2:Plugin , lv2:InstrumentPlugin ;
 lv2:port [ a lv2:InputPort , lv2:ControlPort ; lv2:index 0 ; lv2:symbol "cutoff" ; lv2:name "Cutoff" ;
            lv2:designation param:cutoffFrequency ] ,
          [ a lv2:InputPort , lv2:ControlPort ; lv2:index 1 ; lv2:symbol "on" ; lv2:name "On" ;
            lv2:designation lv2:enabled ] ,
          [ a lv2:InputPort , atom:AtomPort ; lv2:index 2 ; lv2:symbol "notes" ; atom:supports midi:MidiEvent ] ,
          [ a lv2:OutputPort , atom:AtomPort ; lv2:index 3 ; lv2:symbol "notify" ; atom:supports patch:Message ] ,
          [ a lv2:OutputPort , lv2:AudioPort ; lv2:index 4 ; lv2:symbol "out" ] .
""")
            p, = catalog.load_bundle(d)
        self.assertEqual((p.midi_in, p.midi_out, p.is_synth), (["notes"], [], True))
        self.assertEqual([c.key for c in p.controls], ["cutoff"])
        self.assertEqual(category(p), "synth")


class SynthPedalTest(unittest.TestCase):
    def pedal(self, *plugins):
        store = PresetStore(os.path.join(tempfile.mkdtemp(), "presets.json"))
        p = Pedal(Recorder(), families.prepare(list(plugins)), CAP, PLAY, presets=store)
        p.notices = []
        p.notice = p.notices.append
        return p, {x.uri.rsplit("/", 1)[-1]: i for i, x in enumerate(p.plugins)}

    def test_place_and_hint(self):
        p, idx = self.pedal(monolithic(), synth(), effect("cab", "Melon Cab"), effect("chorus", "Melon Chorus"))
        p.load(idx["melon-chorus"])
        p.add_block(idx["melon-cab"])
        p.add_block(idx["JX10"])
        self.assertEqual([b.category for b in p.chain], ["cab", "synth", "mod"])
        self.assertIn("needs Monolithic Synthesis", p.notices[-1])
        p.remove_block(1)
        p.add_block(idx["melon-monolithicsynthesis"])
        p.add_block(idx["JX10"])
        self.assertEqual([b.category for b in p.chain], ["pitch", "cab", "synth", "mod"])
        self.assertIn("turn on MIDI Out", p.notices[-1])
        self.assertEqual(len(p.engine.midi_links), 1)
        p.remove_block(2)
        p.notices.clear()
        p.chain[0].values[MONO_URI + ":midiout"] = 2.0
        p.add_block(idx["JX10"])
        self.assertEqual(p.notices, [])


if __name__ == "__main__":
    unittest.main()
