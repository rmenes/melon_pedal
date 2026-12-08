"""Wi-Fi download of recordings (rec_server.py) and the app's rec_list.

Run from software/melon-pedald:   python3 -m unittest tests/test_rec_server.py -v
"""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import rec_server, recorder                    # noqa: E402
from melon_pedald.__main__ import Pedal                          # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from tests.test_chain import COSTS, Recorder as FakeModHost, costs   # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402


def make_wav(path, frames):
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(3); w.setframerate(48000)
        w.writeframes(b"\0" * frames * 6)


class RecServerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        make_wav(os.path.join(self.dir, "take-0001.wav"), 48000)       # 1.0 s
        make_wav(os.path.join(self.dir, "take-0002.wav"), 24000)
        open(os.path.join(self.dir, "notes.txt"), "w").write("x")
        self.busy = None
        self.srv = rec_server.RecServer(lambda: self.dir, lambda: self.busy, port=0, host="127.0.0.1").start()
        self.base = f"http://127.0.0.1:{self.srv.httpd.server_address[1]}/rec/{self.srv.token}/"

    def tearDown(self):
        self.srv.stop()

    def get(self, url):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, b"", e.headers

    def test_download(self):
        code, body, headers = self.get(self.base + "take-0001.wav")
        self.assertEqual(code, 200)
        self.assertEqual(body, open(os.path.join(self.dir, "take-0001.wav"), "rb").read())
        self.assertEqual(headers["Content-Type"], "audio/wav")

    def test_refused(self):
        bad_token = self.base.replace(self.srv.token, "0" * 16)
        for url in (bad_token + "take-0001.wav", self.base + "notes.txt", self.base + "..%2Fnotes.txt",
                    self.base + "nope.wav", self.base, self.base.rsplit("/", 2)[0] + "/"):
            self.assertEqual(self.get(url)[0], 404, url)
        self.busy = os.path.join(self.dir, "take-0002.wav")            # being recorded: not served
        self.assertEqual(self.get(self.base + "take-0002.wav")[0], 404)

    def test_list(self):
        takes = rec_server.list_takes(self.dir, skip=os.path.join(self.dir, "take-0002.wav"))
        self.assertEqual([t["name"] for t in takes], ["take-0001.wav"])
        self.assertEqual(takes[0]["seconds"], 1.0)
        self.assertGreater(takes[0]["bytes"], 48000 * 6)
        open(os.path.join(self.dir, "take-0009.wav"), "wb").write(b"broken")
        self.assertIsNone([t for t in rec_server.list_takes(self.dir) if t["name"] == "take-0009.wav"][0]["seconds"])

    def test_remote_rec_list(self):
        pedal = Pedal(FakeModHost(), [synth()], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                      Display(enabled=False), PresetStore(os.path.join(self.dir, "p.json")), costs(COSTS))
        pedal.recorder = recorder.Recorder(folder=self.dir)
        pedal.rec_server = self.srv
        hub = RemoteHub(port=0)
        hub.pedal = pedal
        got = []
        hub._handle(type("C", (), {"send": lambda s, m: got.append(m)})(), b'{"op":"rec_list"}')
        ev = got[-1]
        self.assertEqual(ev["ev"], "rec_list")
        self.assertEqual({f["name"] for f in ev["files"]}, {"take-0001.wav", "take-0002.wav"})
        for u in ev["urls"]:
            self.assertIn(f"/rec/{self.srv.token}/", u)

    def test_remote_rec_delete(self):
        pedal = Pedal(FakeModHost(), [synth()], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                      Display(enabled=False), PresetStore(os.path.join(self.dir, "p.json")), costs(COSTS))
        pedal.recorder = recorder.Recorder(folder=self.dir)
        pedal.rec_server = self.srv
        hub = RemoteHub(port=0)
        hub.pedal = pedal
        got, seen = [], []
        hub.broadcast = seen.append
        c = type("C", (), {"send": lambda s, m: got.append(m)})()
        hub._handle(c, b'{"op":"rec_delete","name":"take-0001.wav"}')
        self.assertFalse(os.path.exists(os.path.join(self.dir, "take-0001.wav")))
        self.assertEqual([f["name"] for f in seen[-1]["files"]], ["take-0002.wav"])     # everyone gets the new list
        for bad in ("../p.json", "notes.txt", "take-0001.wav", ""):                        # bad name / already gone
            hub._handle(c, json.dumps({"op": "rec_delete", "name": bad}).encode())
            self.assertEqual(got[-1]["ev"], "error", bad)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "notes.txt")))                # non-WAV file untouched
        pedal.recorder.file = os.path.join(self.dir, "take-0002.wav")                     # being recorded
        hub._handle(c, b'{"op":"rec_delete","name":"take-0002.wav"}')
        self.assertEqual(got[-1]["ev"], "error")
        self.assertTrue(os.path.exists(os.path.join(self.dir, "take-0002.wav")))
        pedal.recorder.file = None


if __name__ == "__main__":
    unittest.main()
