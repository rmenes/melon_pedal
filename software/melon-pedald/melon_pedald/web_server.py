"""Web interface: edit the pedal from a browser on the same network, http://melon-pedal.local:8080

A small HTTP server (standard library only) in front of the remote API (remote.py). The page in web/ speaks the
same JSON messages as the Android app:

  GET  /, /app.js, ...       the page itself (no login: it shows the login form)
  GET  /api/session          {"auth": bool, "name": "Melon Pedal"}
  POST /api/login            {"user", "password"}  -> session cookie
  POST /api/logout
  POST /api/password         {"current", "new"}    -> signs the other browsers out
  GET  /api/events           server-sent events: first {"ev": "stream", "id": ...}, then every {"ev": ...} message
  POST /api/op               {"stream": id, "ops": [{"op": ...}, ...]}   in order; answers arrive as events
  GET  /api/rec/<take>.wav   download of a recording

Everything under /api but session and login needs the cookie (web_auth.py).

It is plain HTTP, meant for the home / studio network. Protection against other web sites open in the same browser:
the cookie is SameSite=Strict, a POST needs a JSON body and (if sent) an Origin that is this pedal, and requests for
a host name that can't be a local one are refused (DNS rebinding).
Wi-Fi changes and TONE3000 downloads stay in the app: a Wi-Fi password doesn't belong on an unencrypted page.
"""
import ipaddress
import json
import os
import queue
import secrets
import shutil
import socket
import threading
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from . import rec_server, web_auth

PORT = 8080
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
# the LCD's fonts, where melon-display/install.sh put them (the page uses the system font without them)
FONT_DIRS = ("/opt/melon-display/melon_display/fonts",
             os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "melon-display", "melon_display", "fonts"))
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"), "/icon.svg": ("icon.svg", "image/svg+xml"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),     # Home Screen app
          **{f"/icon-{n}.png": (f"icon-{n}.png", "image/png") for n in (180, 192, 512)}}
FONTS = ("Fredoka-Variable.ttf", "BarlowSemiCondensed-Medium.ttf", "BarlowSemiCondensed-SemiBold.ttf",
         "BarlowSemiCondensed-Bold.ttf")
COOKIE = "melon_session"
MAX_BODY = 65536
MAX_CONNECTIONS = 48
KEEPALIVE = 15.0                # seconds between comments on a quiet event stream (notices a closed browser)
NOT_ON_WEB = ("wifi_connect", "wifi_forget", "t3k_download", "web_password")
LOCAL_SUFFIXES = (".local", ".lan", ".home", ".internal", ".localdomain", ".home.arpa", ".fritz.box")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def local_host(header):
    """Is this Host header one the pedal can have on a local network (address, plain name, .local, ...)?"""
    try:
        name = (urlsplit("//" + (header or "")).hostname or "").rstrip(".")
    except ValueError:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and ("." not in name or name.endswith(LOCAL_SUFFIXES))


class WebClient:
    """One open page, as RemoteHub sees a client: send() queues, the event stream writes."""

    def __init__(self, token):
        self.id = secrets.token_hex(8)
        self.token = token
        self.out = queue.Queue(maxsize=2000)
        self.alive = True

    def send(self, msg):
        if self.alive:
            try:
                line = json.dumps(msg, separators=(",", ":"), allow_nan=False)
            except ValueError:                 # NaN / Infinity: browsers refuse the whole message
                line = json.dumps(json.loads(json.dumps(msg), parse_constant=lambda _: None))
            try:
                self.out.put_nowait(line)
            except queue.Full:                 # browser stuck: drop it rather than slow the pedal down
                self.alive = False

    def close(self):
        self.alive = False
        try:
            self.out.put_nowait(None)          # wakes the stream
        except queue.Full:
            pass


class _Httpd(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args):
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except Exception:                       # no thread started: nobody else frees the slot
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass                                    # a browser that went away; the handler prints real errors


class WebServer:
    def __init__(self, hub, auth=None, port=PORT, host="0.0.0.0"):
        self.hub = hub
        self.auth = auth or web_auth.WebAuth()
        self.addr = (host, port)
        self.httpd = None
        self.clients = {}                      # stream id -> WebClient
        self.lock = threading.Lock()

    @property
    def port(self):
        return self.httpd.server_address[1] if self.httpd else self.addr[1]

    def start(self):
        handler = type("Handler", (_Handler,), {"web": self})
        self.httpd = _Httpd(self.addr, handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="web-http").start()
        return self

    def stop(self):
        if self.httpd:
            for c in list(self.clients.values()):
                c.close()
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    def info(self):
        """For ev "web": where the page is and whether the password is still the first one."""
        return {"user": web_auth.USER, "default": self.auth.is_default, "port": self.port,
                "host": f"{socket.gethostname().split('.')[0]}.local",
                "urls": [f"http://{ip}:{self.port}" for ip in rec_server.local_ips()]}

    def set_password(self, password, keep=None):
        """Raises ValueError. Pages of the browsers that are signed out by it close."""
        self.auth.set_password(password, keep)
        self.drop_signed_out()

    def drop_signed_out(self):
        for c in list(self.clients.values()):
            if not self.auth.valid(c.token):
                c.close()

    # ---------------------------------------------------------- open pages
    def attach(self, client):
        with self.lock:
            self.clients[client.id] = client
        self.hub.add_client(client)

    def detach(self, client):
        client.alive = False
        with self.lock:
            self.clients.pop(client.id, None)
        self.hub.remove_client(client)


class _Refused(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


class _Handler(BaseHTTPRequestHandler):
    web = None                                 # WebServer
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "MelonPedal", ""
    timeout = 30                               # a silent connection is closed

    def log_message(self, fmt, *args):         # quiet: the journal shows the controller's own lines
        pass

    # ------------------------------------------------------------- answers
    def _head(self, code, ctype, length=None, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()

    def _json(self, obj, code=200, extra=()):
        body = json.dumps(obj).encode()
        self._head(code, "application/json", len(body), [("Cache-Control", "no-store"), *extra])
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, path, ctype, cache="no-cache", extra=()):
        try:
            f = open(path, "rb")
        except OSError:
            raise _Refused(404, "not found")
        with f:
            self._head(200, ctype, os.fstat(f.fileno()).st_size, [("Cache-Control", cache), *extra])
            if self.command != "HEAD":
                shutil.copyfileobj(f, self.wfile, 256 * 1024)

    # ------------------------------------------------------------ requests
    def _token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return None
        return c.value if c else None

    def _need_login(self):
        token = self._token()
        if not self.web.auth.valid(token):
            raise _Refused(401, "sign in first")
        return token

    def _cookie(self, token):
        age = web_auth.SESSION_DAYS * 86400 if token else 0
        return "Set-Cookie", f"{COOKIE}={token or ''}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict"

    def _body(self):
        """The JSON object of a POST; refuses what a page of another web site could send."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            raise _Refused(403, "wrong origin")
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            raise _Refused(415, "send JSON")
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise _Refused(411, "length required")
        if not 0 <= n <= MAX_BODY:
            raise _Refused(413, "too big")
        try:
            d = json.loads(self.rfile.read(n))
        except ValueError:
            raise _Refused(400, "bad JSON")
        if not isinstance(d, dict):
            raise _Refused(400, "bad JSON")
        return d

    def _run(self, routes):
        try:
            if not local_host(self.headers.get("Host")):
                raise _Refused(403, "open the pedal by its address or .local name")
            path = urlsplit(self.path).path
            if path.startswith("/api/rec/") and self.command != "POST":
                return self._take(path.rsplit("/", 1)[1])
            fn = routes.get(path)
            if fn is None:
                raise _Refused(404, "not found")
            fn()
        except _Refused as e:
            self.close_connection = True        # a refused body may not have been read
            self._json({"error": str(e)}, e.code, [("Connection", "close")])
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:                  # a bad request must never take the pedal down
            print(f"! web {self.command} {urlsplit(self.path).path}: {e!r}")
            self.close_connection = True

    def do_GET(self):
        self._run({**{p: lambda n=n, t=t: self._file(os.path.join(WEB_DIR, n), t) for p, (n, t) in STATIC.items()},
                   **{f"/fonts/{n}": lambda n=n: self._font(n) for n in FONTS},
                   "/api/session": self._session, "/api/events": self._events})

    do_HEAD = do_GET

    def do_POST(self):
        self._run({"/api/login": self._login, "/api/logout": self._logout, "/api/password": self._password,
                   "/api/op": self._op})

    def _font(self, name):
        path = next((p for p in (os.path.join(d, name) for d in FONT_DIRS) if os.path.isfile(p)), "")
        self._file(path, "font/ttf", "max-age=604800")

    def _take(self, name):
        self._need_login()
        r = self.web.hub.pedal.recorder
        folder = r.current_folder() if r else None
        if not folder or not rec_server.NAME.match(name) or os.path.join(folder, name) == r.file:
            raise _Refused(404, "no such recording")
        self._file(os.path.join(folder, name), "audio/wav", "no-store",
                   [("Content-Disposition", f'attachment; filename="{name}"')])

    # -------------------------------------------------------------- login
    def _session(self):
        self._json({"auth": self.web.auth.valid(self._token()), "name": self.web.hub.name})

    def _check(self, fn):
        try:
            return fn()
        except web_auth.TooManyTries as e:
            raise _Refused(429, f"Too many wrong passwords. Try again in {e.args[0]} seconds.")

    def _login(self):
        d = self._body()
        token = self._check(lambda: self.web.auth.login(d.get("user", ""), d.get("password"), self.client_address[0]))
        if token is None:
            print(f"! web: wrong login from {self.client_address[0]}")
            raise _Refused(403, "Wrong username or password.")
        print(f"web: signed in from {self.client_address[0]}")
        self._json({"ok": True}, extra=[self._cookie(token)])

    def _logout(self):
        self._body()
        self.web.auth.logout(self._token())
        self.web.drop_signed_out()
        self._json({"ok": True}, extra=[self._cookie(None)])

    def _password(self):
        d = self._body()
        token = self._need_login()
        if not self._check(lambda: self.web.auth.check(d.get("current"), self.client_address[0])):
            raise _Refused(403, "The current password is wrong.")
        try:
            self.web.set_password(d.get("new"), keep=token)
        except ValueError as e:
            raise _Refused(400, str(e)[:1].upper() + str(e)[1:] + ".")
        print(f"web: password changed from {self.client_address[0]}")
        self._json({"ok": True})
        self.web.hub.broadcast(self.web.hub.msg_web())

    # ---------------------------------------------------------- the editor
    def _op(self):
        d = self._body()
        token = self._need_login()
        client = self.web.clients.get(d.get("stream")) if isinstance(d.get("stream"), str) else None
        if client is None or client.token != token:
            raise _Refused(409, "reconnect")     # the page opens a new event stream
        ops = d.get("ops")
        if not isinstance(ops, list) or not all(isinstance(m, dict) for m in ops):
            raise _Refused(400, "bad ops")
        for m in ops:
            if m.get("op") in NOT_ON_WEB:
                client.send({"ev": "error", "msg": "this is only possible in the Android app"})
            else:
                self.web.hub._handle(client, json.dumps(m))
        self._json({"ok": True})

    def _events(self):
        token = self._need_login()
        self.close_connection = True
        self._head(200, "text/event-stream", None, [("Cache-Control", "no-store"), ("Connection", "close")])
        if self.command == "HEAD":
            return
        client = WebClient(token)
        client.send({"ev": "stream", "id": client.id})
        self.web.attach(client)
        try:
            self.web.drop_signed_out()           # the password may have changed since the check above
            self.web.hub._handle(client, '{"op":"hello","app":"web","proto":1}')
            while client.alive:
                try:
                    line = client.out.get(timeout=KEEPALIVE)
                except queue.Empty:
                    self.wfile.write(b":\n\n")
                    continue
                if line is not None:
                    self.wfile.write(b"data: " + line.encode() + b"\n\n")
        finally:
            self.web.detach(client)
