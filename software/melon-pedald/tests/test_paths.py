"""Signal paths: several paths (own input / output), splits into parallel branches, presets, the xrun check.

Run from software/melon-pedald:   python3 -m unittest tests/test_paths.py -v
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from melon_pedald import audio_io                                   # noqa: E402
from melon_pedald.__main__ import ChainError, Pedal                 # noqa: E402
from melon_pedald.display import Display                            # noqa: E402
from melon_pedald.presets import PresetStore                        # noqa: E402
from test_chain import BASE, COSTS, IDX, PLUGINS, Recorder, costs   # noqa: E402

CAP = [f"system:capture_{k}" for k in range(1, 5)]
PB = [f"system:playback_{k}" for k in range(1, 5)]


def fx(b, port):
    return f"effect_{b.inst}:{port}"


class PathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.engine = Recorder()
        self.store = PresetStore(os.path.join(self.tmp, "presets.json"))
        self.jack = mock.patch.object(audio_io, "jack_counts", return_value=(4, 4))   # a 4 in / 4 out interface
        self.jack.start()
        self.p = Pedal(self.engine, PLUGINS, [CAP[1]], PB[:2], Display(enabled=False), self.store, costs(COSTS))
        self.p.load(IDX["Dirt"])

    def tearDown(self):
        self.jack.stop()

    def by_name(self, name):
        return next(b for b in self.p.chain if b.short_name == name)

    def test_one_path_unchanged(self):
        b = self.p.chain[0]
        self.assertEqual(self.p.paths_entries(), [{"in": "2", "out": "1+2", "branches": 0}])
        self.assertEqual(self.engine.links, {(CAP[1], fx(b, "in_1")), (CAP[1], fx(b, "in_2")),
                                             (fx(b, "out_1"), PB[0]), (fx(b, "out_2"), PB[1])})

    def test_second_path_own_input_and_output(self):
        p = self.p
        self.assertEqual(p.max_paths(), 4)
        n = p.add_path()
        self.assertEqual(n, 1)
        self.assertEqual(p.paths_entries()[1], {"in": "1", "out": "3", "branches": 0})   # first free mono ports
        self.assertIn((CAP[0], PB[2]), self.engine.links)                                  # empty path = dry
        p.add_block(IDX["Reverberare"], path=1)
        rev = self.by_name("Reverberare")
        self.assertEqual(rev.path, 1)
        self.assertNotIn((CAP[0], PB[2]), self.engine.links)
        self.assertIn((CAP[0], fx(rev, "in_1")), self.engine.links)
        self.assertIn((fx(rev, "out_1"), PB[2]), self.engine.links)
        dirt = self.by_name("Dirt")
        self.assertIn((fx(dirt, "out_1"), PB[0]), self.engine.links)                       # path 1 untouched
        self.assertFalse(any(a.startswith(f"effect_{dirt.inst}") and b == PB[2] for a, b in self.engine.links))
        p.set_path_io(1, inp="4", out="4")
        self.assertIn((CAP[3], fx(rev, "in_1")), self.engine.links)
        self.assertIn((fx(rev, "out_1"), PB[3]), self.engine.links)

    def test_path_limit_follows_the_interface(self):
        p = self.p
        with mock.patch.object(audio_io, "jack_counts", return_value=(2, 2)):           # PreSonus iOne
            self.assertEqual(p.max_paths(), 2)
            p.add_path()
            with self.assertRaises(ChainError):
                p.add_path()

    def test_split_and_merge(self):
        p = self.p
        p.set_branches(0, 2)
        p.add_block(IDX["NAM"], path=0, seg="branch", lane=0)
        p.add_block(IDX["Chorus"], path=0, seg="branch", lane=1)
        p.add_block(IDX["Reverberare"], path=0, seg="post")
        self.assertEqual([(b.short_name, b.seg, b.lane) for b in p.chain],
                         [("Dirt", "pre", 0), ("NAM", "branch", 0), ("Chorus", "branch", 1), ("Reverberare", "post", 0)])
        dirt, nam, cho, rev = p.chain
        links = self.engine.links
        for br in (nam, cho):                                   # split: Dirt feeds both branches
            self.assertIn((fx(dirt, "out_1"), fx(br, "in_1")), links)
            self.assertIn((fx(br, "out_1"), fx(rev, "in_1")), links)   # merge: both feed the reverb
        self.assertIn((fx(rev, "out_1"), PB[0]), links)
        self.assertFalse(any(a.startswith(f"effect_{nam.inst}") and b.startswith(f"effect_{cho.inst}") for a, b in links))

    def test_empty_branch_is_dry_and_unsplit_keeps_series(self):
        p = self.p
        p.set_branches(0, 3)
        p.add_block(IDX["Delay 2290"], path=0, seg="branch", lane=1)
        dirt, dly = p.chain
        self.assertIn((fx(dirt, "out_1"), PB[0]), self.engine.links)    # branch A (empty) = dry to the outputs
        self.assertIn((fx(dly, "out_1"), PB[0]), self.engine.links)     # branch B
        p.remove_branch(0, 0)                                           # A goes, B moves up
        self.assertEqual((dly.seg, dly.lane), ("branch", 0))
        self.assertEqual(p.paths[0]["branches"], 2)
        p.set_branches(0, 0)
        self.assertEqual([(b.short_name, b.seg) for b in p.chain], [("Dirt", "pre"), ("Delay 2290", "pre")])
        self.assertIn((fx(dirt, "out_1"), fx(dly, "in_1")), self.engine.links)

    def test_move_inside_section_and_place_elsewhere(self):
        p = self.p
        p.add_path()
        p.add_block(IDX["Chorus"])                       # next to the selected block (path 1)
        self.assertEqual([b.short_name for b in p.chain], ["Dirt", "Chorus"])
        p.add_block(IDX["Cab"], path=1)
        with self.assertRaises(ChainError):              # Chorus -> Cab's place: another path
            p.move_block(1, 2)
        p.place_block(1, path=1)
        self.assertEqual([(b.short_name, b.path) for b in p.chain], [("Dirt", 0), ("Cab", 1), ("Chorus", 1)])
        self.assertEqual(p.block.short_name, "Chorus")   # the moved block is selected

    def test_preset_keeps_the_rig(self):
        p = self.p
        p.add_path()
        p.set_path_io(1, inp="1", out="4")
        p.add_block(IDX["Reverberare"], path=1)
        p.set_branches(0, 2)
        p.add_block(IDX["Chorus"], path=0, seg="branch", lane=1)
        p.save_preset(0, "Rig")
        saved = self.store.get(0)
        self.assertEqual(saved["paths"], [{"in": "2", "out": "1+2", "branches": 2}, {"in": "1", "out": "4", "branches": 0}])
        self.assertFalse(p.edited)
        p.set_path_io(1, out="3")
        self.assertTrue(p.edited)
        p.load_preset(0)
        self.assertFalse(p.edited)
        self.assertEqual(p.path_io(1), ("1", "4"))
        # an old (one path) preset brings back a single path
        self.store.slots[1] = {"name": "Old", "chain": [{"plugin": BASE + "dirt", "values": {}}]}
        p.load_preset(1)
        self.assertEqual(len(p.paths), 1)
        self.assertEqual([(b.short_name, b.loc) for b in p.chain], [("Dirt", (0, "pre", 0))])
        p.load_preset(0)
        self.assertEqual([(b.short_name, b.loc) for b in p.chain],
                         [("Dirt", (0, "pre", 0)), ("Chorus", (0, "branch", 1)), ("Reverberare", (1, "pre", 0))])

    def test_state_survives_restart(self):
        p = self.p
        p.add_path()
        p.add_block(IDX["Cab"], path=1)
        snap = p.snapshot()
        q = Pedal(Recorder(), PLUGINS, [CAP[1]], PB[:2], Display(enabled=False), self.store, costs(COSTS))
        self.assertTrue(q.restore(snap))
        self.assertEqual([(b.short_name, b.path) for b in q.chain], [("Dirt", 0), ("Cab", 1)])
        self.assertEqual(len(q.paths), 2)

    def test_xrun_check_blames_only_new_dropouts(self):
        p = self.p

        class Meter:
            xruns = 0
            rate = 0.0

            def peak(self, s):
                return 10.0

            def load(self):
                return 5.0

            def xrun_rate(self, since=None, seconds=3.0):
                return self.rate

        p.meter = m = Meter()
        m.rate = 150.0                                   # the interface already drops out (buffer too small)
        p.add_block(IDX["Chorus"])
        b = self.by_name("Chorus")
        p._after_add(b, 150.0, time.time())
        self.assertIn(b, p.chain)                        # not the block's fault: it stays
        m.rate = 40.0
        p._after_add(b, 0.0, time.time())                # clean before, dropouts after: removed
        self.assertNotIn(b, p.chain)


if __name__ == "__main__":
    unittest.main()
