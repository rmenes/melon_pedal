"""Player (looper): WAV reading, the audio callback's voice, the controller with a fake player process,
footswitches, MIDI actions and the remote API. No JACK needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_player.py -v
"""
import json
import os
import struct
import sys
import tempfile
import time
import unittest
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np                                              # noqa: E402

from melon_pedald import hardware, midi_map, player              # noqa: E402
from melon_pedald.__main__ import Pedal                          # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.play_worker import Voice, WavError, prepare, read_wav   # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder as FakeModHost, costs   # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402

# fake play_worker: logs every command, answers like the real one
FAKE = r'''
import os, sys
log = open(os.environ["FAKE_PLAY_LOG"], "a")
print("ready 48000", flush=True)
for line in sys.stdin:
    line = line.strip()
    log.write(line + "\n"); log.flush()
    cmd, _, arg = line.partition(" ")
    if cmd == "load":
        print("loaded 2.00 2" if os.path.exists(arg) else "error no such file", flush=True)
    elif cmd == "play":
        print("playing", flush=True)
'''


def write_wav(path, frames, channels=2, rate=48000, width=3):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        x = (np.linspace(-0.5, 0.5, frames * channels) * (2 ** (8 * width - 1) - 1)).astype("<i4")
        b = x.view(np.uint8).reshape(-1, 4)[:, :width].tobytes()
        w.writeframes(b)


def wait(cond, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class WavTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_pcm_24_and_16(self):
        for width in (2, 3):
            p = os.path.join(self.tmp, f"t{width}.wav")
            write_wav(p, 1000, channels=2, width=width)
            rate, x, cut = read_wav(p)
            self.assertEqual((rate, x.shape, cut), (48000, (1000, 2), False))
            self.assertAlmostEqual(float(x[0, 0]), -0.5, places=3)
            self.assertAlmostEqual(float(x[-1, 1]), 0.5, places=3)

    def test_float_extensible(self):
        p = os.path.join(self.tmp, "f.wav")
        data = np.array([0.25, -0.25, 1.0, -1.0], dtype="<f4").tobytes()
        fmt = struct.pack("<HHIIHHHHIH14s", 0xFFFE, 1, 44100, 44100 * 4, 4, 32, 22, 32, 4, 3, b"\x00" * 14)
        body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
        with open(p, "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", len(body)) + body)
        rate, x, _ = read_wav(p)
        self.assertEqual(rate, 44100)
        self.assertEqual(x[:, 0].tolist(), [0.25, -0.25, 1.0, -1.0])

    def test_too_long_is_cut(self):
        p = os.path.join(self.tmp, "long.wav")
        write_wav(p, 48000 * 3, channels=1, width=2)
        rate, x, cut = read_wav(p, max_seconds=2)
        self.assertTrue(cut)
        self.assertEqual(len(x), 96000)

    def test_not_wav(self):
        p = os.path.join(self.tmp, "x.wav")
        with open(p, "wb") as f:
            f.write(b"hello world, not audio")
        with self.assertRaises(WavError):
            read_wav(p)

    def test_prepare(self):
        x = np.ones((4800, 1), np.float32)
        y = prepare(x, 48000, 48000, 2)
        self.assertEqual(y.shape, (4800, 2))
        self.assertEqual(float(y[0, 0]), 0.0)                 # faded edges: a clean loop point
        self.assertEqual(float(y[2400, 1]), 1.0)
        self.assertLess(float(y[-1, 0]), 0.01)
        st = np.stack([np.full(4800, 0.2), np.full(4800, 0.6)], axis=1).astype(np.float32)
        self.assertAlmostEqual(float(prepare(st, 48000, 48000, 1)[2400, 0]), 0.4, places=5)   # mono out: mixed
        self.assertEqual(len(prepare(x, 44100, 48000, 2)), round(4800 * 48000 / 44100))       # resampled


class VoiceTest(unittest.TestCase):
    def voice(self, n=1000):
        v = Voice(48000)
        v.cmds.append(("buf", np.ones((n, 2), np.float32)))
        return v

    def test_once_ends(self):
        v = self.voice(1000)
        self.assertIsNone(v.render(256, 2))                    # nothing until play
        v.cmds.append(("play", False))
        total = 0
        for _ in range(5):
            out = v.render(256, 2)
            if out is None:
                break
            total += int((out[:, 0] != 0).sum())
        self.assertEqual(list(v.events), ["ended"])
        self.assertFalse(v.playing)
        self.assertLessEqual(total, 1000)

    def test_loop_wraps_and_stop_fades(self):
        v = self.voice(300)
        v.cmds.append(("play", True))
        for _ in range(10):
            out = v.render(256, 2)
        self.assertTrue(v.playing)
        self.assertEqual(float(out[-1, 0]), 1.0)               # ramped up, still going around
        v.cmds.append(("stop",))
        out = v.render(256, 2)
        self.assertLess(float(out[-1, 0]), float(out[0, 0]))  # fading out, no click
        for _ in range(5):
            if v.render(256, 2) is None:
                break
        self.assertFalse(v.playing)
        self.assertIn("stopped", list(v.events))


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.rec = os.path.join(self.tmp, "Recordings")
        os.makedirs(self.rec)
        write_wav(os.path.join(self.rec, "take-0001.wav"), 4800)
        write_wav(os.path.join(self.rec, "take-0002.wav"), 4800)
        self.log = os.path.join(self.tmp, "log.txt")
        os.environ["FAKE_PLAY_LOG"] = self.log
        fake = os.path.join(self.tmp, "fake_play.py")
        with open(fake, "w") as f:
            f.write(FAKE)
        self.cmd = [sys.executable, fake]
        self.ports = ["system:playback_1", "system:playback_2"]
        self.events = []

    def make(self, path=None):
        return player.Player(lambda: self.rec, lambda: self.ports, path=path, command=self.cmd,
                             on_event=lambda k, t: self.events.append((k, t)))

    def commands(self):
        return open(self.log).read().split("\n") if os.path.exists(self.log) else []


class PlayerTest(_Base):
    def test_select_play_stop(self):
        pl = self.make()
        with self.assertRaises(player.PlayerError):
            pl.play()                                           # no take chosen
        pl.select("take-0001.wav")
        self.assertTrue(wait(lambda: pl.seconds == 2.0))
        self.assertIn(("state", "Player: take-0001.wav ready"), self.events)
        self.assertTrue(pl.toggle())
        self.assertTrue(pl.playing and pl.play_mode == "loop")
        self.assertFalse(pl.toggle())
        self.assertFalse(pl.playing)
        pl.play("once")
        self.assertEqual(pl.play_mode, "once")
        self.assertTrue(wait(lambda: "play once" in self.commands()))
        c = self.commands()
        self.assertEqual(c[0], "ports system:playback_1 system:playback_2")
        self.assertIn("load " + os.path.join(self.rec, "take-0001.wav"), c)
        self.assertIn("play loop", c)
        self.assertIn("stop", c)
        pl.close()

    def test_bad_name_and_missing_file(self):
        pl = self.make()
        for bad in ("../etc/passwd.wav", "take-0099.wav"):
            with self.assertRaises(player.PlayerError):
                pl.select(bad)
        self.assertIsNone(pl.proc)

    def test_settings_kept(self):
        path = os.path.join(self.tmp, "player.json")
        pl = self.make(path)
        pl.select("take-0002.wav")
        pl.set_mode("once")
        pl.set_level(-60)                                       # clamped
        pl.close()
        again = self.make(path)
        self.assertEqual((again.file, again.mode, again.level), ("take-0002.wav", "once", player.LEVEL_MIN))

    def test_ports_follow_and_delete(self):
        pl = self.make()
        pl.select("take-0001.wav")
        self.ports = ["system:playback_3"]
        pl.ports_changed()
        self.assertTrue(wait(lambda: "ports system:playback_3" in self.commands()))
        pl.file_deleted("take-0001.wav")
        self.assertIsNone(pl.file)
        self.assertTrue(wait(lambda: "unload" in self.commands()))
        pl.close()

    def test_process_dies(self):
        pl = self.make()
        pl.select("take-0001.wav")
        pl.play()
        pl.proc.kill()
        self.assertTrue(wait(lambda: pl.proc is None))
        self.assertFalse(pl.playing)
        self.assertTrue(any(k == "error" and "JACK" in t for k, t in self.events))


class PedalPlayerTest(_Base):
    def pedal(self):
        pedal = Pedal(FakeModHost(), [synth()], ["system:capture_1"], list(self.ports),
                      Display(enabled=False), PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        pedal.player = self.make()
        hub = RemoteHub(port=0)
        hub.pedal = pedal
        self.seen = []
        hub.broadcast = self.seen.append
        pedal.display = hub.wrap(pedal.display)
        self.sent = []
        hub.display._send = self.sent.append
        self.client = type("C", (), {"send": lambda _, m: self.seen.append(m)})()
        return pedal, hub

    def test_remote(self):
        pedal, hub = self.pedal()
        hub._handle(self.client, b'{"op":"player_set","file":"take-0002.wav","mode":"once","level":-3}')
        ev = [m for m in self.seen if m.get("ev") == "player"][-1]
        self.assertEqual((ev["file"], ev["mode"], ev["level"]), ("take-0002.wav", "once", -3.0))
        hub._handle(self.client, b'{"op":"player"}')
        ev = [m for m in self.seen if m.get("ev") == "player"][-1]
        self.assertTrue(ev["playing"] and ev["play_mode"] == "once")
        self.assertEqual(self.sent[-1]["play"]["mode"], "once")          # LCD header: PLAY m:ss
        hub._handle(self.client, b'{"op":"player","on":false}')
        self.assertFalse(pedal.player.playing)
        self.assertIsNone(self.sent[-1]["play"])
        hub._handle(self.client, b'{"op":"rec_delete","name":"take-0002.wav"}')   # no recorder here: error
        hub._handle(self.client, b'{"op":"get","what":"player"}')
        self.assertIn("player", hub.msg_player()["ev"])
        hub._handle(self.client, b'{"op":"player_set","file":"nope.wav"}')
        self.assertTrue(any(m.get("ev") == "error" and "nope.wav" in m["msg"] for m in self.seen))
        pedal.player.close()

    def test_footswitches(self):
        pedal, hub = self.pedal()
        pedal.player.select("take-0001.wav")
        pedal.foot_press()                              # default: bypass
        self.assertTrue(pedal.bypassed)
        pedal.foot_press()
        hub._handle(self.client, b'{"op":"hw_set","fs1":"player","fs2":"player"}')
        self.assertEqual((pedal.hw.fs1, pedal.hw.fs2), ("player", "player"))
        pedal.foot_press()
        self.assertTrue(pedal.player.playing)
        self.assertFalse(pedal.bypassed)
        pedal.foot_press()
        self.assertFalse(pedal.player.playing)
        self.assertTrue(pedal.foot2_down())             # on the way down: starts at once
        self.assertTrue(pedal.player.playing)
        pedal.foot2_press()                             # the release does nothing more
        self.assertTrue(pedal.player.playing)
        pedal.foot2_hold()                              # hold: once <-> loop for the next play
        self.assertEqual(pedal.player.mode, "once")
        self.assertTrue(pedal.foot2_down())
        self.assertFalse(pedal.player.playing)
        pedal.hw.fs2 = "scenes"
        self.assertFalse(pedal.foot2_down())
        hub._handle(self.client, b'{"op":"hw_set","fs2":"loop"}')
        self.assertTrue(any(m.get("ev") == "error" for m in self.seen))
        pedal.player.close()

    def test_midi_actions(self):
        pedal, hub = self.pedal()
        pedal.player.select("take-0001.wav")
        rule = {a: midi_map.clean_rule({"type": "cc", "num": 20, "action": a})
                for a in ("player", "player_once", "player_loop", "player_stop")}
        pedal.midi_action(rule["player_once"])
        self.assertEqual((pedal.player.playing, pedal.player.play_mode), (True, "once"))
        pedal.midi_action(rule["player_loop"])                     # from the top, in loop
        self.assertEqual(pedal.player.play_mode, "loop")
        pedal.midi_action(rule["player"])
        self.assertFalse(pedal.player.playing)
        pedal.midi_action(rule["player"])
        pedal.midi_action(rule["player_stop"])
        self.assertFalse(pedal.player.playing)
        pedal.player.close()


class HardwareTest(unittest.TestCase):
    def test_footswitch_settings(self):
        path = os.path.join(tempfile.mkdtemp(), "hw.json")
        hw = hardware.HardwareSettings(path)
        self.assertEqual((hw.fs1, hw.fs2), ("bypass", "scenes"))
        hw.set_footswitch(2, "player")
        hw.save()
        self.assertEqual(json.load(open(path))["fs2"], "player")
        self.assertEqual(hardware.HardwareSettings(path).fs2, "player")
        with self.assertRaises(ValueError):
            hw.set_footswitch(1, "scenes")
        hw.reset()
        self.assertEqual(hw.fs2, "scenes")


if __name__ == "__main__":
    unittest.main()
