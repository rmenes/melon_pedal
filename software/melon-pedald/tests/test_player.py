"""Melon Player block (software/melon-player): the real plugin's .ttl with a fake mod-host. Footswitches, MIDI,
the remote API, presets that never start a take, the take list and the "playing" feedback. No JACK needed.
(The plugin's own audio is tested in software/melon-player/tests.)

Run from software/melon-pedald:   python3 -m unittest tests/test_player.py -v
"""
import json
import os
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import catalog, hardware, library, midi_map, player   # noqa: E402
from melon_pedald.__main__ import Pedal                          # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.engine import Feedback                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder as FakeModHost, costs   # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402

BUNDLE = os.path.join(os.path.dirname(__file__), "..", "..", "melon-player", "melon-player.lv2")
PLAYER = next(p for p in catalog.load_bundle(BUNDLE))


def write_wav(path, frames=4800):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\x00\x10" * frames)


class PlayerBlockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.rec = os.path.join(self.tmp, "Recordings")
        os.makedirs(self.rec)
        for n in (1, 2, 3):
            write_wav(os.path.join(self.rec, f"take-000{n}.wav"), 4800 * n)
        self.engine = FakeModHost()
        self.pedal = Pedal(self.engine, [synth(), PLAYER], ["system:capture_1"],
                           ["system:playback_1", "system:playback_2"], Display(enabled=False),
                           PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        self.pedal.libs["REC"] = library.Library(library.Path(self.rec), library.REC_EXTS)
        self.pedal.libs["REC"].refresh()
        self.pedal.load(0)                                   # a synth block, then the player
        self.pedal.add_block(1)
        self.b = self.pedal.player_block()
        self.hub = RemoteHub(port=0)
        self.hub.pedal = self.pedal
        self.seen = []
        self.hub.broadcast = self.seen.append
        self.pedal.display = self.hub.wrap(self.pedal.display)
        self.sent = []
        self.hub.display._send = self.sent.append
        self.client = type("C", (), {"send": lambda _, m: self.seen.append(m)})()

    def op(self, msg):
        self.hub._handle(self.client, json.dumps(msg).encode())

    def ev(self, name):
        return [m for m in self.seen if m.get("ev") == name][-1]

    def val(self, short):
        return self.b.values[self.b.plugin.control(short).key]

    def test_plugin_and_chain_place(self):
        self.assertEqual([c.short_id for c in PLAYER.controls], ["play", "mode", "take_index", "level"])
        self.assertEqual(PLAYER.monitor, ["playing"])
        self.assertEqual(self.pedal.chain[-1].plugin.name, "Melon Player")      # last: after the effects
        self.assertEqual(self.b.tag, "PLAY")
        self.assertIn(f"monitor_output {self.b.inst} playing", self.engine.log)
        self.assertEqual(self.pedal.lib_of(PLAYER.control("take_index")).root, library.Path(self.rec))

    def test_remote_choose_play_stop(self):
        self.op({"op": "player_set", "file": "take-0002.wav", "mode": "once", "level": -6})
        self.assertEqual(self.val("take_index"), 1.0)                       # position in the Recordings list
        self.assertIn(f"param_set {self.b.inst} take_index 1", self.engine.log)
        ev = self.ev("player")
        self.assertEqual((ev["file"], ev["mode"], ev["level"], ev["available"]), ("take-0002.wav", "once", -6.0, True))
        self.op({"op": "player"})
        ev = self.ev("player")
        self.assertTrue(ev["playing"] and ev["play_mode"] == "once")
        self.assertAlmostEqual(ev["seconds"], 0.2)
        self.assertEqual(self.engine.log[-1], f"param_set {self.b.inst} play 1")
        self.assertEqual([m for m in self.sent if "play" in m][-1]["play"]["mode"], "once")   # LCD header
        self.op({"op": "player", "on": False})
        self.assertFalse(self.pedal.play.playing)
        self.assertEqual(self.val("play"), 0.0)
        self.op({"op": "player_set", "file": "nope.wav"})
        self.assertIn("nope.wav", self.ev("error")["msg"])

    def test_no_take_no_block(self):
        self.pedal.player_play()
        self.assertEqual(self.val("play"), 0.0)                              # "choose a take first"
        self.pedal.remove_block(len(self.pedal.chain) - 1)
        self.assertIsNone(self.pedal.player_block())
        self.assertFalse(self.pedal.player_toggle())
        self.assertFalse(self.hub.msg_player()["available"])

    def test_one_shot_end_turns_play_off(self):
        self.pedal.set_file(self.b.plugin.control("take_index"), "take-0001.wav", self.b)
        self.pedal.player_play("once")
        self.assertEqual(self.val("play"), 1.0)
        Feedback(self.pedal.on_patch, lambda: 0)._message(f"output_set {self.b.inst} playing 0.000000")
        self.assertEqual(self.val("play"), 0.0)                              # next press plays again
        self.assertFalse(self.pedal.play.playing)
        self.pedal.player_play()                                             # without feedback: off then on
        self.engine.log.clear()
        self.pedal.play.stop()
        self.pedal.player_play()
        self.assertEqual(self.engine.log[-2:], [f"param_set {self.b.inst} play 0", f"param_set {self.b.inst} play 1"])

    def test_footswitches_and_midi(self):
        self.pedal.set_file(self.b.plugin.control("take_index"), "take-0003.wav", self.b)
        self.pedal.hw.fs1, self.pedal.hw.fs2 = "player", "player"
        self.pedal.foot_press()
        self.assertTrue(self.pedal.play.playing)
        self.assertFalse(self.pedal.bypassed)
        self.pedal.foot_press()
        self.assertFalse(self.pedal.play.playing)
        self.assertTrue(self.pedal.foot2_down())
        self.assertTrue(self.pedal.play.playing)
        self.pedal.foot2_hold()                                              # once <-> loop
        self.assertEqual(self.val("mode"), 0.0)
        rule = {a: midi_map.clean_rule({"type": "cc", "num": 20, "action": a})
                for a in ("player", "player_once", "player_loop", "player_stop")}
        self.pedal.midi_action(rule["player_loop"])
        self.assertEqual((self.val("mode"), self.val("play")), (1.0, 1.0))
        self.pedal.midi_action(rule["player_stop"])
        self.assertEqual(self.val("play"), 0.0)
        self.pedal.midi_action(rule["player_once"])
        self.assertEqual((self.val("mode"), self.val("play")), (0.0, 1.0))
        self.pedal.set_block_on(self.b, False)                               # block off: the take stops
        self.assertEqual(self.val("play"), 0.0)
        self.pedal.player_play()                                             # Play switches it on again
        self.assertTrue(self.b.on)

    def test_presets_never_start_it(self):
        self.pedal.set_file(self.b.plugin.control("take_index"), "take-0002.wav", self.b)
        self.pedal.player_play()
        self.pedal.save_preset(0, "Jam")
        entry = self.pedal.presets.get(0)["chain"][-1]
        self.assertEqual(entry["values"]["play"], 0.0)
        self.assertEqual(entry["files"]["take_index"], "take-0002.wav")
        self.assertFalse(self.pedal.edited)                                  # Play on is not an edit
        self.assertEqual(self.pedal.snapshot()["chain"][-1]["values"]["play"], 0.0)
        self.assertTrue(self.pedal.scene_skip(self.b, self.b.plugin.control("play")))
        self.engine.log.clear()
        self.pedal.load_preset(0)                                            # same chain: the take keeps playing
        self.assertNotIn(f"param_set {self.b.inst} play 0", self.engine.log)
        self.assertTrue(self.pedal.play.playing)

    def test_deleted_take_moves_the_others(self):
        c = self.b.plugin.control("take_index")
        self.pedal.set_file(c, "take-0003.wav", self.b)
        self.assertEqual(self.val("take_index"), 2.0)
        os.remove(os.path.join(self.rec, "take-0001.wav"))
        self.pedal.take_deleted("take-0001.wav")
        self.assertEqual(self.val("take_index"), 1.0)                        # same file, new place
        self.assertEqual(self.b.files[c.key], "take-0003.wav")
        os.remove(os.path.join(self.rec, "take-0003.wav"))
        self.pedal.take_deleted("take-0003.wav")
        self.assertIsNone(self.b.files.get(c.key))
        self.assertEqual(self.val("take_index"), -1.0)


class HardwareTest(unittest.TestCase):
    def test_footswitch_settings(self):
        path = os.path.join(tempfile.mkdtemp(), "hw.json")
        hw = hardware.HardwareSettings(path)
        self.assertEqual((hw.fs1, hw.fs2), ("bypass", "scenes"))
        hw.set_footswitch(2, "player")
        hw.save()
        self.assertEqual(hardware.HardwareSettings(path).fs2, "player")
        with self.assertRaises(ValueError):
            hw.set_footswitch(1, "scenes")


class TransportTest(unittest.TestCase):
    def test_only_players_play(self):
        self.assertTrue(player.is_transport(PLAYER, PLAYER.control("play")))
        self.assertFalse(player.is_transport(PLAYER, PLAYER.control("level")))
        self.assertFalse(player.is_player(synth()))


if __name__ == "__main__":
    unittest.main()
