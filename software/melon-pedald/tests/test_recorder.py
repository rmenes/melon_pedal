"""Recorder (takes of the outputs), with a fake recorder program. No JACK needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_recorder.py -v
"""
import json
import os
import stat
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import recorder                                # noqa: E402
from melon_pedald.__main__ import Pedal                          # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder as FakeModHost, costs   # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402

FAKE = """#!/bin/sh
# fake recorder: remember the arguments, write the file on Ctrl-C (like rec_worker)
echo "$@" > "$FAKE_ARGS"
for last; do :; done
trap 'echo RIFF > "$last"; exit 0' INT
while :; do sleep 0.05; done
"""
DIES = """#!/bin/sh
echo "Can not connect to JACK" >&2
exit 1
"""


def script(folder, name, text):
    path = os.path.join(folder, name)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "Recordings")
        os.environ["FAKE_ARGS"] = os.path.join(self.tmp, "args.txt")
        self.fake = script(self.tmp, "jack_capture", FAKE)

    def test_takes_numbered_and_args(self):
        r = recorder.Recorder(folder=self.out, command=[self.fake])
        path = r.start(["system:playback_1", "system:playback_2"])
        self.assertTrue(path.endswith("take-0001.wav"))
        self.assertTrue(r.on)
        args = open(os.environ["FAKE_ARGS"]).read().split()
        self.assertEqual(args[args.index("--bitdepth") + 1], "24")
        self.assertEqual(args[args.index("--channels") + 1], "2")
        self.assertEqual([args[i + 1] for i, a in enumerate(args) if a == "--port"],
                         ["system:playback_1", "system:playback_2"])
        got = r.stop()
        self.assertEqual(got[0], path)
        self.assertFalse(r.on)
        self.assertTrue(os.path.exists(path))           # written on SIGINT
        self.assertTrue(r.start(["system:playback_3"]).endswith("take-0002.wav"))
        args = open(os.environ["FAKE_ARGS"]).read().split()
        self.assertEqual(args[args.index("--channels") + 1], "1")
        r.stop()

    def test_missing_program(self):
        r = recorder.Recorder(folder=self.out, command=[os.path.join(self.tmp, "nope")])
        with self.assertRaises(recorder.RecorderError):
            r.start(["system:playback_1"])

    def test_dies_at_once(self):
        r = recorder.Recorder(folder=self.out, command=[script(self.tmp, "dies", DIES)])
        with self.assertRaises(recorder.RecorderError) as e:
            r.start(["system:playback_1"])
        self.assertIn("JACK", str(e.exception))
        self.assertFalse(r.on)

    def test_unexpected_end_reported(self):
        ended = []
        r = recorder.Recorder(folder=self.out, command=[self.fake], on_end=ended.append)
        r.start(["system:playback_1"])
        r.proc.kill()
        for _ in range(50):
            if ended:
                break
            time.sleep(0.05)
        self.assertTrue(ended and "recording stopped" in ended[0])
        self.assertFalse(r.on)

    def test_pedal_and_remote(self):
        pedal = Pedal(FakeModHost(), [synth()], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                      Display(enabled=False), PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        pedal.recorder = recorder.Recorder(folder=self.out, command=[self.fake])
        hub = RemoteHub(port=0)
        hub.pedal = pedal
        seen = []
        hub.broadcast = seen.append
        pedal.display = hub.wrap(pedal.display)
        sent = []
        hub.display._send = sent.append
        hub._handle(type("C", (), {"send": lambda self, m: seen.append(m)})(), b'{"op":"rec","on":true}')
        self.assertTrue(pedal.recorder.on)
        ev = [m for m in seen if m.get("ev") == "rec"][-1]
        self.assertTrue(ev["on"] and ev["file"] == "take-0001.wav")
        self.assertIsNotNone(sent[-1]["rec_since"])          # LCD: REC timer
        hub._handle(type("C", (), {"send": lambda self, m: seen.append(m)})(), b'{"op":"rec","on":false}')
        ev = [m for m in seen if m.get("ev") == "rec"][-1]
        self.assertFalse(ev["on"])
        self.assertEqual(ev["last"]["file"], "take-0001.wav")
        self.assertIsNone(sent[-1]["rec_since"])
        self.assertFalse([m for m in seen if m.get("ev") == "error"])


class WorkerTest(unittest.TestCase):
    def test_pcm_conversion(self):
        import numpy as np
        from melon_pedald.rec_worker import to_pcm
        block = np.array([[0.0, 1.0], [-1.0, 0.5], [2.0, -2.0]], dtype=np.float32)   # 3 frames x 2 ch
        b24 = to_pcm(block, 24)
        self.assertEqual(len(b24), 3 * 2 * 3)
        vals = [int.from_bytes(b24[i:i + 3], "little", signed=True) for i in range(0, len(b24), 3)]
        self.assertEqual(vals, [0, 8388607, -8388607, 4194304, 8388607, -8388607])   # clipped at +-1
        b16 = to_pcm(block, 16)
        self.assertEqual(np.frombuffer(b16, "<i2").tolist(), [0, 32767, -32767, 16384, 32767, -32767])

    def test_pcm_from_worker_layout(self):
        """Exactly what rec_worker.drain() passes: per-channel blocks from the ring buffer, transposed."""
        import numpy as np
        from melon_pedald.rec_worker import to_pcm
        n, bs = 2, 256
        left, right = np.linspace(-1, 1, bs, dtype=np.float32), np.full(bs, 0.5, np.float32)
        data = left.tobytes() + right.tobytes()                       # ring buffer: [ch1 block][ch2 block]
        block = np.frombuffer(data, dtype=np.float32).reshape(n, bs).T   # (frames, channels), not contiguous
        out = to_pcm(block, 24)
        self.assertEqual(len(out), bs * n * 3)
        first = [int.from_bytes(out[i:i + 3], "little", signed=True) for i in (0, 3, 6, 9)]
        self.assertEqual(first[0], -8388607)                          # frame 0 left
        self.assertEqual(first[1], 4194304)                           # frame 0 right (0.5)
        self.assertEqual(first[3], 4194304)                           # frame 1 right: channels interleaved
        self.assertEqual(len(to_pcm(block, 16)), bs * n * 2)

    def test_worker_writes_valid_wav(self):
        """The wave module's header after writeframes is valid even before close (power-loss case)."""
        import wave
        import numpy as np
        from melon_pedald.rec_worker import to_pcm
        path = os.path.join(tempfile.mkdtemp(), "t.wav")
        raw = open(path, "wb")
        wf = wave.open(raw, "wb")
        wf.setnchannels(2); wf.setsampwidth(3); wf.setframerate(48000)
        wf.writeframes(to_pcm(np.zeros((256, 2), np.float32), 24))
        raw.flush()                                          # as rec_worker does after each batch
        with wave.open(path, "rb") as r:                     # read while the writer is still open
            self.assertEqual((r.getnchannels(), r.getsampwidth(), r.getnframes()), (2, 3, 256))
        wf.close()
        raw.close()


if __name__ == "__main__":
    unittest.main()
