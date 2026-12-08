"""Tests of the backlog features (2026-12): NAM gain staging, trails, scenes, seamless preset crossfades with
melon-mix, MIDI Program Change, clip indicator, timing stats, TONE3000 downloads, buffer setting.

Run from software/melon-pedald:   python3 -m unittest tests/test_backlog.py -v
"""
import io
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from melon_pedald import buffer, levels, scenes, tone3000                 # noqa: E402
from melon_pedald import chain as chainmod                               # noqa: E402
from melon_pedald.__main__ import ChainError, Pedal                       # noqa: E402
from melon_pedald.catalog import Control, Plugin                          # noqa: E402
from melon_pedald.display import Display                                  # noqa: E402
from melon_pedald.library import Library, NAM_EXTS                        # noqa: E402
from melon_pedald.mixer import ClipWatch, Mixer                           # noqa: E402
from melon_pedald.presets import PresetStore                              # noqa: E402

from test_chain import BASE, COSTS, IDX, PLUGINS, Recorder, costs, plugin  # noqa: E402

NAM_GAIN = [Control("param", BASE + "nam:in_cal", "Input Calibration", 0, 1, 0, toggled=True),
            Control("param", BASE + "nam:in_dbu", "Interface Level", -20, 30, 12, unit="dBu"),
            Control("param", BASE + "nam:handoff", "Calibrated Out", 0, 1, 0, toggled=True)]
from test_chain import NAM_EXTRA                                            # noqa: E402
NAM2 = plugin("nam", "Melon NAM", extra=NAM_EXTRA + NAM_GAIN)
PLUGS = [p if p.name != "Melon NAM" else NAM2 for p in PLUGINS]


class FakeMixer(Mixer):
    def __init__(self):
        super().__init__()
        self.ok = True
        self.calls = []

    def _ask(self, text):
        self.calls.append(text)
        return "ok" if text.split()[0] in ("fade", "gain") else "pong melon-mix 1 a"


def make_pedal(tmp, mixer=None, dbu=None):
    store = PresetStore(os.path.join(tmp, "presets.json"))
    p = Pedal(Recorder(), PLUGS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
              Display(enabled=True, port=59999), store, costs(COSTS))
    p.input_dbu = dbu
    p.mixer = mixer
    return p


def value(block, sid):
    return block.values[block.plugin.control(sid).key]


class LevelsTest(unittest.TestCase):
    def setUp(self):
        self.p = make_pedal(tempfile.mkdtemp(), dbu=2.2)
        self.p.load(IDX["Dirt"])

    def test_interface_level_and_handoff(self):
        p = self.p
        p.add_block(IDX["NAM"])
        p.add_block(IDX["NAM"])                       # drive capture into amp capture
        nams = [b for b in p.chain if levels.is_nam(b)]
        self.assertEqual(len(nams), 2)
        for b in nams:
            self.assertEqual(value(b, "in_cal"), 1.0)
            self.assertAlmostEqual(value(b, "in_dbu"), 2.2)
        self.assertEqual([value(b, "handoff") for b in nams], [1.0, 0.0])   # only the first feeds a NAM
        p.remove_block(p.chain.index(nams[1]))
        self.assertEqual(value(nams[0], "handoff"), 0.0)

    def test_hidden_and_not_an_edit(self):
        p = self.p
        p.add_block(IDX["NAM"])
        shown = [c.short_id for pg in p.layout() for c in pg if c]
        self.assertFalse(set(levels.MANAGED) & set(shown))
        p.save_preset(0, "Amp")
        p.input_dbu = 8.0                              # another interface
        p.apply_levels()
        self.assertFalse(p.edited)

    def test_unknown_interface_level(self):
        self.assertIsNone(levels.interface_dbu({"MELON_INPUT_DBU": ""}))
        self.assertEqual(levels.interface_dbu({"MELON_INPUT_DBU": "8.7"}), 8.7)
        p = make_pedal(tempfile.mkdtemp(), dbu=None)
        p.load(IDX["NAM"])
        self.assertEqual(value(p.block, "in_cal"), 0.0)


class TrailsTest(unittest.TestCase):
    def setUp(self):
        self.p = make_pedal(tempfile.mkdtemp())
        self.p.load(IDX["Dirt"])
        self.p.add_block(IDX["Delay 2290"])
        self.p.add_block(IDX["Chorus"])

    def test_delay_rings_then_bypasses(self):
        p, eng = self.p, self.p.engine
        d = next(b for b in p.chain if b.short_name == "Delay 2290")
        dirt = next(b for b in p.chain if b.short_name == "Dirt")
        p.block_on(p.chain.index(d), False)
        fx = f"effect_{d.inst}"
        self.assertIn(d.inst, p.ring)
        self.assertFalse(any(l[1].startswith(fx) for l in eng.links))      # no longer fed
        self.assertTrue(any(l[0].startswith(fx) for l in eng.links))       # its tail still goes on
        chorus = next(b for b in p.chain if b.short_name == "Chorus")
        self.assertEqual(p.chain[-1], d)                                   # Dirt > Chorus > Delay
        self.assertIn((f"effect_{chorus.inst}:out_1", "system:playback_1"), eng.links)   # dry around it
        self.assertNotIn(f"bypass {d.inst} 1", eng.log)
        p._ring_end(d, p.ring_gen[d.inst])
        self.assertNotIn(d.inst, p.ring)
        self.assertIn(f"bypass {d.inst} 1", eng.log)

    def test_back_on_stops_ringing_and_global_bypass_has_no_tails(self):
        p = self.p
        d = next(b for b in p.chain if b.short_name == "Delay 2290")
        p.block_on(p.chain.index(d), False)
        p.block_on(p.chain.index(d), True)
        self.assertNotIn(d.inst, p.ring)
        p.block_on(p.chain.index(d), False)
        p.set_bypass(True)
        self.assertFalse(p.ring)

    def test_trails_off_and_non_delay(self):
        p = self.p
        c = next(b for b in p.chain if b.short_name == "Chorus")
        p.block_on(p.chain.index(c), False)
        self.assertFalse(p.ring)
        p.hw.trails = False
        d = next(b for b in p.chain if b.short_name == "Delay 2290")
        p.block_on(p.chain.index(d), False)
        self.assertFalse(p.ring)


class ScenesTest(unittest.TestCase):
    def setUp(self):
        self.mix = FakeMixer()
        self.p = make_pedal(tempfile.mkdtemp(), mixer=self.mix)
        self.p.load(IDX["Dirt"])
        self.p.add_block(IDX["Chorus"])

    def gain(self, name="Dirt"):
        b = next(b for b in self.p.chain if b.short_name == name)
        return b, b.plugin.control("gain")

    def test_save_recall_at_once(self):
        p = self.p
        b, g = self.gain()
        p.save_scene(0, "Rhythm")
        b.values[g.key] = 9.0
        p.set_block_on(p.chain[1], False)
        p.save_scene(1, "Lead")
        p.scenes[1]["trim"] = 2.0
        p.recall_scene(0)
        self.assertEqual(b.values[g.key], 5.0)
        self.assertTrue(p.chain[1].on)
        self.assertEqual(p.scene, 0)
        p.recall_scene(1)
        self.assertEqual(b.values[g.key], 9.0)
        self.assertFalse(p.chain[1].on)
        self.assertIn("gain 2.00 20", self.mix.calls)              # level trim through melon-mix

    def test_ramp(self):
        p = self.p
        b, g = self.gain()
        p.save_scene(0)
        b.values[g.key] = 10.0
        p.save_scene(1)
        p.recall_scene(0)
        p.set_scene_ramp(0.2)
        p.recall_scene(1)
        self.assertLess(b.values[g.key], 10.0)                    # moving, not there yet
        time.sleep(0.35)
        self.assertAlmostEqual(b.values[g.key], 10.0)

    def test_saved_with_preset_and_edited(self):
        p = self.p
        b, g = self.gain()
        p.save_scene(0, "A")
        b.values[g.key] = 7.0
        p.save_scene(2, "C")
        p.save_preset(3, "Song")
        self.assertFalse(p.edited)
        p.recall_scene(0)
        self.assertFalse(p.edited)                                 # a stored scene is not an edit
        b.values[g.key] = 1.0
        self.assertTrue(p.edited)
        p.load_preset(3)
        self.assertEqual([sc is not None for sc in p.scenes], [True, False, True, False])
        self.assertEqual(p.scenes[2]["name"], "C")
        p.blank_preset(5)
        self.assertEqual(p.scenes, scenes.empty())

    def test_step_and_errors(self):
        p = self.p
        with self.assertRaises(ChainError):
            p.recall_scene(3)
        p.save_scene(1)
        p.save_scene(3)
        p.scene = None
        p.step_scene(+1)
        self.assertEqual(p.scene, 1)
        p.step_scene(+1)
        self.assertEqual(p.scene, 3)
        p.step_scene(+1)
        self.assertEqual(p.scene, 1)
        p.step_scene(-1)
        self.assertEqual(p.scene, 3)

    def test_scene_skips_other_plugin(self):
        p = self.p
        p.save_scene(0)
        p.load(IDX["Shifter"])                                     # the selected block gets another plugin
        plan = scenes.plan(p.scenes[0], p.chain, p.scene_skip)
        self.assertEqual([b.short_name for b, _, _ in plan], ["Dirt"])   # the Shifter block is left alone


class CrossfadeTest(unittest.TestCase):
    def setUp(self):
        self.mix = FakeMixer()
        self.p = make_pedal(tempfile.mkdtemp(), mixer=self.mix)
        p = self.p
        p.load(IDX["Dirt"])
        p.save_preset(0, "Dirty")
        p.load(IDX["Chorus"])
        p.add_block(IDX["Delay 2290"])
        p.save_preset(1, "Wet")

    def test_routes_through_mixer(self):
        p, eng = self.p, self.p.engine
        self.assertIn(("melon-mix:out_1", "system:playback_1"), eng.links)
        self.assertIn(("system:capture_1", "melon-mix:in_1"), eng.links)
        last = p.chain[-1]
        self.assertIn((f"effect_{last.inst}:out_1", f"melon-mix:{'ab'[p.mix_side]}_1"), eng.links)

    def test_new_chain_beside_old_then_fade(self):
        p, eng = self.p, self.p.engine
        old = list(p.chain)
        old_side = p.mix_side
        p.load_preset(0)                                           # other plugins: crossfade
        self.assertIsNotNone(p.fading)
        self.assertEqual(p.fading["chain"], old)
        self.assertNotEqual(p.mix_side, old_side)
        new = p.chain[0]
        self.assertNotIn(new.inst, [b.inst for b in old])
        self.assertIn((f"effect_{old[-1].inst}:out_1", f"melon-mix:{'ab'[old_side]}_1"), eng.links)   # still heard
        self.assertIn((f"effect_{new.inst}:out_1", f"melon-mix:{'ab'[p.mix_side]}_1"), eng.links)
        p._fade_start(p.fade_gen)
        self.assertIn(f"fade {'ab'[p.mix_side]} 20", self.mix.calls)
        p._fade_end(p.fade_gen)
        self.assertIsNone(p.fading)
        for b in old:
            self.assertIn(f"remove {b.inst}", eng.log)
        self.assertFalse(any(l[0].startswith(f"effect_{old[0].inst}:") for l in eng.links))

    def test_next_preset_during_a_fade(self):
        p = self.p
        p.load_preset(0)
        p.load_preset(1)                                           # the first fade is finished at once
        self.assertIsNotNone(p.fading)
        self.assertEqual(len({b.inst for b in p.chain} & {b.inst for b in p.fading["chain"]}), 0)

    def test_no_crossfade_without_mixer_or_dsp(self):
        p = self.p
        self.mix.ok = False
        p.load_preset(0)
        self.assertIsNone(p.fading)                                # rebuilt with a short gap, as before
        self.mix.ok = True
        p.costs.costs[BASE + "dirt"] = 75.0                        # both chains together: over the limit
        p.load_preset(1)
        self.assertIsNone(p.fading)


class MidiPcTest(unittest.TestCase):
    def setUp(self):
        self.p = make_pedal(tempfile.mkdtemp())
        self.p.load(IDX["Dirt"])
        self.p.save_preset(4, "Five")
        self.p.load(IDX["Chorus"])
        self.p.slot = None

    def test_chain_mode(self):
        self.p.midi("20:0   Program change          0, program 4")
        self.assertEqual(self.p.slot, 4)
        self.assertEqual(self.p.chain[0].short_name, "Dirt")

    def test_scene_mode_and_off(self):
        p = self.p
        p.hw.set_pc("scene")
        p.save_scene(2)
        p.midi("20:0   Program change          3, program 6")       # 6 % 4 = scene C
        self.assertEqual(p.scene, 2)
        p.hw.set_pc("off")
        p.midi("20:0   Program change          0, program 4")
        self.assertNotEqual(p.slot, 4)
        with self.assertRaises(ValueError):
            p.hw.set_pc("nonsense")


class ClipAndTimingTest(unittest.TestCase):
    def test_clip_watch(self):
        hits = []
        w = ClipWatch(None, hits.append, hold=1.0, inputs_used=lambda: 1)
        self.assertEqual(w.check({"in": [0.5, 1.0], "out": [0.2, 0.2]}, now=10.0), [])   # input 2 not in use
        self.assertEqual(w.check({"in": [0.99, 0], "out": [0.98, 0]}, now=10.0), ["in", "out"])
        self.assertEqual(w.check({"in": [0.99, 0], "out": [0.0, 0]}, now=10.5), [])      # held 1 s
        self.assertEqual(w.check({"in": [0.99, 0], "out": [0.0, 0]}, now=11.2), ["in"])
        self.assertEqual(w.counts, {"in": 3, "out": 1})

    def test_pedal_clip(self):
        p = make_pedal(tempfile.mkdtemp())
        p.load(IDX["Dirt"])
        p.on_clip("out")
        self.assertEqual(p.clips["out"], 1)
        self.assertGreater(p.clip_until, time.monotonic())
        self.assertEqual(p.dsp()["clips"], {"in": 0, "out": 1})

    def test_timing_stats(self):
        class Client:
            blocksize, samplerate = 128, 48000

            def set_xrun_callback(self, f):
                self.cb = f

            def activate(self):
                pass

            def cpu_load(self):
                return 10.0
        c = Client()
        m = chainmod.DspMeter(client=c)
        for v in (20.0, 95.0, 40.0):
            m.add(v)
        c.cb(2500.0)                                    # an xrun, 2.5 ms late
        st = m.stats()
        self.assertGreaterEqual(st["worst"], 95.0)
        self.assertGreaterEqual(st["high"], 1)
        self.assertEqual(st["late"], 1)
        self.assertEqual(st["xrun_ms"], 2.5)
        self.assertEqual(st["period_ms"], 2.67)
        m.reset()
        self.assertEqual(m.stats()["late"], 0)


class Tone3000Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.lib = Library(root=__import__("pathlib").Path(self.tmp), exts=NAM_EXTS)
        self.events = []
        self.sent = []

        def opener(req, timeout=0):
            self.sent.append(req)
            return io.BytesIO(b'{"version": "0.5"}')
        self.t3k = tone3000.Tone3000({"NAM": self.lib, "IR": self.lib}, self.events.append, opener=opener)

    def test_download_index_and_token(self):
        done = []
        rel = self.t3k.download({"url": "https://www.tone3000.com/api/v1/models/5/download", "token": "tok",
                                 "format": "nam", "tone": "JCM/800", "name": "Crunch", "tone_id": 7, "model_id": 5},
                                on_done=lambda k, r, mid: done.append(r))
        for _ in range(100):
            if done:
                break
            time.sleep(0.02)
        self.assertEqual(rel, "TONE3000/JCM800/Crunch.nam")
        self.assertEqual(done, [rel])
        self.assertIn(rel, self.lib.files)
        self.assertEqual(self.t3k.ids_of("NAM", rel), {"tone_id": 7, "model_id": 5})
        self.assertEqual(self.t3k.find("NAM", 5), rel)
        self.assertEqual(self.sent[0].unredirected_hdrs.get("Authorization"), "Bearer tok")
        self.assertEqual(self.events[-1]["state"], "done")
        self.assertNotIn(".tone3000.json", self.lib.files)            # the index is hidden from the library

    def test_token_only_for_tone3000(self):
        self.t3k.download({"url": "https://cdn.example.com/f.nam", "token": "tok", "format": "nam",
                           "tone": "T", "name": "M", "model_id": 9})
        for _ in range(100):
            if self.events and self.events[-1]["state"] != "downloading":
                break
            time.sleep(0.02)
        self.assertNotIn("Authorization", self.sent[0].unredirected_hdrs)
        self.assertNotIn("Authorization", self.sent[0].headers)

    def test_refused(self):
        with self.assertRaises(ValueError):
            self.t3k.download({"url": "http://www.tone3000.com/x", "format": "nam", "model_id": 1})
        with self.assertRaises(ValueError):
            self.t3k.download({"url": "https://www.tone3000.com/x", "format": "proteus", "model_id": 1})


class BufferTest(unittest.TestCase):
    def test_write(self):
        d = tempfile.mkdtemp()
        path = buffer.write("Sono", 128, 2, folder=d)
        self.assertIn("PERIOD=128", open(path).read())
        with self.assertRaises(ValueError):
            buffer.write("Sono", 100, 2, folder=d)
        with self.assertRaises(ValueError):
            buffer.write("none", 128, 2, folder=d)
        self.assertEqual(buffer.latency_ms(128, 2, 48000), 8.0)


class MissingFileTest(unittest.TestCase):
    def test_fetched_file_goes_into_the_block(self):
        import pathlib
        tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(tmp, "TONE3000", "JCM"))
        open(os.path.join(tmp, "TONE3000", "JCM", "Crunch.nam"), "w").write("{}")
        p = make_pedal(tempfile.mkdtemp())
        p.libs["NAM"] = Library(root=pathlib.Path(tmp), exts=NAM_EXTS)
        p.libs["NAM"].refresh()
        p.load(IDX["NAM"])
        c = p.block.plugin.control("model_index")
        p.missing = [{"kind": "NAM", "path": "Old name/Crunch.nam", "block": p.block.inst, "key": c.key,
                      "tone_id": 7, "model_id": 5}]
        p.t3k_done("NAM", "TONE3000/JCM/Crunch.nam", 5)           # same model, new name
        self.assertEqual(p.block.files[c.key], "TONE3000/JCM/Crunch.nam")
        self.assertEqual(p.missing, [])


class PresetFieldsTest(unittest.TestCase):
    def test_t3k_ids_in_preset(self):
        p = make_pedal(tempfile.mkdtemp())
        p.load(IDX["Dirt"])
        b = p.block
        b.files = {"k": "TONE3000/A/B.nam"}
        b.t3k = {"k": {"tone_id": 1, "model_id": 2}, "gone": {"tone_id": 3}}
        from melon_pedald.presets import chain_entries
        e = chain_entries([b])[0]
        self.assertEqual(e["t3k"], {"k": {"tone_id": 1, "model_id": 2}})


if __name__ == "__main__":
    unittest.main()
