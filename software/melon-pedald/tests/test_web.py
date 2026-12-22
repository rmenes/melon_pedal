"""Web interface (web_server.py, web_auth.py): login, password, who is refused, events and operations.

Run from software/melon-pedald:   python3 -m unittest tests/test_web.py -v
"""
import http.client
import json
import os
import stat
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import recorder, web_auth                      # noqa: E402
from melon_pedald.__main__ import Pedal                          # noqa: E402
from melon_pedald.display import Display                         # noqa: E402
from melon_pedald.presets import PresetStore                     # noqa: E402
from melon_pedald.remote import RemoteHub                        # noqa: E402
from melon_pedald.web_server import WebClient, WebServer, local_host   # noqa: E402
from tests.test_chain import COSTS, Recorder as FakeModHost, costs   # noqa: E402
from tests.test_plugin_presets import synth                      # noqa: E402

FAST = 1000            # PBKDF2 rounds: the tests are not about its strength


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "web.json")
        self.auth = web_auth.WebAuth(self.path, FAST)

    def test_first_password(self):
        self.assertTrue(self.auth.is_default)
        self.assertTrue(self.auth.valid(self.auth.login("melon", "melon")))
        self.assertTrue(self.auth.login(" Melon ", "melon"))          # phone keyboards: capital, space
        self.assertIsNone(self.auth.login("root", "melon"))
        self.assertIsNone(self.auth.login("melon", None))
        self.assertFalse(self.auth.valid(""))
        self.assertFalse(self.auth.valid("x"))

    def test_kept_across_restarts(self):
        self.auth.set_password("water slice é")
        token = self.auth.login("melon", "water slice é")
        again = web_auth.WebAuth(self.path, FAST)
        self.assertFalse(again.is_default)
        self.assertTrue(again.valid(token))
        self.assertIsNone(again.login("melon", "melon"))
        self.assertTrue(again.login("melon", "water slice é"))
        text = open(self.path).read()
        self.assertNotIn(token, text)
        self.assertNotIn("slice", text)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_change_signs_the_others_out(self):
        mine, other = self.auth.login("melon", "melon"), self.auth.login("melon", "melon")
        self.auth.set_password("seedless", keep=mine)
        self.assertTrue(self.auth.valid(mine))
        self.assertFalse(self.auth.valid(other))

    def test_bad_new_password(self):
        for bad in ("", "abcd", "x" * 129, None, 12345):
            with self.assertRaises(ValueError):
                self.auth.set_password(bad)
        self.assertTrue(self.auth.login("melon", "melon"))

    def test_not_saved_is_not_changed(self):
        self.auth.path = "/proc/nope/web.json"
        with self.assertRaises(ValueError):
            self.auth.set_password("seedless")
        self.assertTrue(self.auth.check("melon"))

    def test_guessing_is_slowed_down(self):
        for _ in range(web_auth.MAX_FAILS):
            self.assertIsNone(self.auth.login("melon", "guess", "10.0.0.9"))
        with self.assertRaises(web_auth.TooManyTries):
            self.auth.login("melon", "melon", "10.0.0.9")
        self.assertTrue(self.auth.login("melon", "melon", "10.0.0.2"))    # another address is not locked

    def test_oldest_browser_is_dropped(self):
        tokens = [self.auth.login("melon", "melon") for _ in range(web_auth.MAX_SESSIONS + 1)]
        self.assertFalse(self.auth.valid(tokens[0]))
        self.assertTrue(self.auth.valid(tokens[-1]))

    def test_broken_file(self):
        open(self.path, "w").write("{")
        self.assertTrue(web_auth.WebAuth(self.path, FAST).login("melon", "melon"))


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.pedal = Pedal(FakeModHost(), [synth()], ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=False), PresetStore(os.path.join(self.tmp, "p.json")), costs(COSTS))
        self.pedal.recorder = recorder.Recorder(folder=self.tmp)
        self.hub = RemoteHub(port=0)
        self.hub.pedal = self.pedal
        self.pedal.display = self.hub.wrap(self.pedal.display)
        self.pedal.load(0)
        self.hub.web = self.web = WebServer(self.hub, web_auth.WebAuth(None, FAST), port=0, host="127.0.0.1").start()
        self.streams = []

    def tearDown(self):
        for c in self.streams:
            c.close()
        self.web.stop()

    def req(self, method, path, body=None, cookie=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.web.port, timeout=5)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        if cookie:
            headers["Cookie"] = f"melon_session={cookie}"
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
            body = body if isinstance(body, (str, bytes)) else json.dumps(body)
        c.request(method, path, body, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if r.headers["Content-Type"] == "application/json" else data), r.headers

    def login(self, password="melon"):
        code, _, headers = self.req("POST", "/api/login", {"user": "melon", "password": password})
        self.assertEqual(code, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])
        return headers["Set-Cookie"].split(";")[0].split("=", 1)[1]

    def events(self, cookie):
        """An open page: (stream id, next(ev name) -> message)."""
        c = http.client.HTTPConnection("127.0.0.1", self.web.port, timeout=5)
        c.request("GET", "/api/events", headers={"Cookie": f"melon_session={cookie}"})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.streams.append(c)

        def wait(ev):
            while True:
                line = r.readline()
                if not line:
                    return None                              # the pedal closed the page
                if line.startswith(b"data: "):
                    m = json.loads(line[6:])
                    if m["ev"] == ev:
                        return m
        return wait("stream")["id"], wait

    def test_page_and_login_wall(self):
        code, body, headers = self.req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"Melon Pedal", body)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        for path in ("/app.js", "/app.css", "/icon.svg", "/manifest.webmanifest", "/icon-180.png"):
            self.assertEqual(self.req("GET", path)[0], 200, path)
        for path in ("/web_auth.py", "/../web_auth.py", "/api/nope", "/fonts/../../web.json"):
            self.assertEqual(self.req("GET", path)[0], 404, path)
        self.assertEqual(self.req("GET", "/api/session")[1]["auth"], False)
        self.assertEqual(self.req("GET", "/api/events")[0], 401)
        self.assertEqual(self.req("GET", "/api/rec/take-0001.wav")[0], 401)
        self.assertEqual(self.req("POST", "/api/op", {"stream": "x", "ops": []})[0], 401)
        self.assertEqual(self.req("POST", "/api/password", {"current": "melon", "new": "abcdef"})[0], 401)

    def test_other_web_sites_are_refused(self):
        good = {"user": "melon", "password": "melon"}
        host = f"127.0.0.1:{self.web.port}"
        self.assertEqual(self.req("POST", "/api/login", good, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.req("POST", "/api/login", good, Content_Type="text/plain")[0], 415)
        self.assertEqual(self.req("POST", "/api/login", good, Host="evil.example")[0], 403)
        self.assertEqual(self.req("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.req("POST", "/api/login", good, Origin=f"http://{host}")[0], 200)

    def test_local_names(self):
        for ok in ("melon-pedal.local:8080", "192.168.1.40:8080", "[fe80::1]:8080", "melon-pedal", "melon-pedal.fritz.box"):
            self.assertTrue(local_host(ok), ok)
        for bad in ("", None, "evil.example", "local.evil.example:8080", "[", "melon-pedal.local.evil.example"):
            self.assertFalse(local_host(bad), bad)

    def test_bad_bodies(self):
        self.assertEqual(self.req("POST", "/api/login", "[1]")[0], 400)
        self.assertEqual(self.req("POST", "/api/login", "{")[0], 400)
        self.assertEqual(self.req("POST", "/api/login", b"\xff\xfe")[0], 400)

    def test_edit(self):
        cookie = self.login()
        stream, wait = self.events(cookie)
        self.assertIn("web", wait("hello")["features"])
        plugin = wait("plugin")
        self.assertEqual(wait("web")["default"], True)
        i = next(n for n, c in enumerate(plugin["controls"]) if c["k"] == "float")
        c = plugin["controls"][i]
        code, _, _ = self.req("POST", "/api/op", {"stream": stream, "ops": [
            {"op": "set", "gen": plugin["gen"], "i": i, "v": c["max"]}, {"op": "bypass", "on": True}]}, cookie)
        self.assertEqual(code, 200)
        self.assertEqual(wait("bypass")["on"], True)
        self.assertTrue(self.pedal.bypassed)
        self.assertEqual(self.pedal.values[self.pedal.plugin.controls[i].key], c["max"])
        # a stream of another login, or none
        self.assertEqual(self.req("POST", "/api/op", {"stream": stream, "ops": []}, self.login())[0], 409)
        self.assertEqual(self.req("POST", "/api/op", {"stream": "x", "ops": []}, cookie)[0], 409)
        self.assertEqual(self.req("POST", "/api/op", {"stream": stream, "ops": [1]}, cookie)[0], 400)

    def test_kept_out_of_the_web(self):
        cookie = self.login()
        stream, wait = self.events(cookie)
        for op in ("web_password", "wifi_connect", "wifi_forget", "t3k_download"):
            self.req("POST", "/api/op", {"stream": stream, "ops": [{"op": op, "password": "abcdef"}]}, cookie)
            self.assertIn("Android app", wait("error")["msg"])
        self.assertTrue(self.web.auth.is_default)

    def test_password_from_the_web(self):
        mine, other = self.login(), self.login()
        _, wait_other = self.events(other)
        code, d, _ = self.req("POST", "/api/password", {"current": "wrong", "new": "seedless"}, mine)
        self.assertEqual(code, 403)
        self.assertEqual(self.req("POST", "/api/password", {"current": "melon", "new": "abc"}, mine)[0], 400)
        self.assertEqual(self.req("POST", "/api/password", {"current": "melon", "new": "seedless"}, mine)[0], 200)
        self.assertIsNone(wait_other("nothing"))                 # the other browser's page was closed
        self.assertTrue(self.req("GET", "/api/session", cookie=mine)[1]["auth"])
        self.assertFalse(self.req("GET", "/api/session", cookie=other)[1]["auth"])
        self.login("seedless")

    def test_password_from_the_app(self):
        cookie, seen = self.login(), []
        app = type("App", (), {"send": lambda _, m: seen.append(m)})()
        self.hub._handle(app, json.dumps({"op": "web_password", "password": "abc"}))
        self.assertEqual(seen[-1]["result"]["ok"], False)
        self.hub._handle(app, json.dumps({"op": "web_password", "password": "seedless"}))
        self.assertEqual((seen[-1]["ev"], seen[-1]["default"], seen[-1]["result"]["ok"]), ("web", False, True))
        self.assertFalse(self.req("GET", "/api/session", cookie=cookie)[1]["auth"])
        self.login("seedless")

    def test_logout(self):
        cookie = self.login()
        _, wait = self.events(cookie)
        self.assertEqual(self.req("POST", "/api/logout", {}, cookie)[0], 200)
        self.assertIsNone(wait("nothing"))
        self.assertEqual(self.req("GET", "/api/events", cookie=cookie)[0], 401)

    def test_too_many_tries(self):
        for _ in range(web_auth.MAX_FAILS):
            self.assertEqual(self.req("POST", "/api/login", {"user": "melon", "password": "x"})[0], 403)
        self.assertEqual(self.req("POST", "/api/login", {"user": "melon", "password": "melon"})[0], 429)

    def test_recording(self):
        cookie = self.login()
        open(os.path.join(self.tmp, "take-0001.wav"), "wb").write(b"RIFF1234")
        code, body, headers = self.req("GET", "/api/rec/take-0001.wav", cookie=cookie)
        self.assertEqual((code, body), (200, b"RIFF1234"))
        self.assertIn("take-0001.wav", headers["Content-Disposition"])
        for bad in ("p.json", "..%2Fp.json", "take-0009.wav", ""):
            self.assertEqual(self.req("GET", f"/api/rec/{bad}", cookie=cookie)[0], 404, bad)

    def test_closed_page_is_forgotten(self):
        _, wait = self.events(self.login())
        wait("web")
        self.assertEqual(len(self.hub.clients), 1)
        next(iter(self.web.clients.values())).close()
        end = time.time() + 3
        while self.hub.clients and time.time() < end:
            time.sleep(0.02)
        self.assertEqual((self.hub.clients, self.web.clients), ([], {}))

    def test_numbers_browsers_refuse(self):
        c = WebClient("t")
        c.send({"ev": "levels", "in_peak": float("-inf"), "out_peak": -3.0})
        self.assertEqual(json.loads(c.out.get_nowait()), {"ev": "levels", "in_peak": None, "out_peak": -3.0})


if __name__ == "__main__":
    unittest.main()
