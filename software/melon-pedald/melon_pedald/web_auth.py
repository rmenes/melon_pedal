"""Login of the web interface (web_server.py): one user, a salted password hash and the browsers signed in.

The user is always "melon". The password starts as "melon" and is changed from the web interface (needs the current
one) or from the Android app over Bluetooth (doesn't: that is also the way back in when it is forgotten).
Changing it signs every other browser out.

File: ~/.config/melon-pedald/web.json (mode 600): PBKDF2-SHA256 of the password, and a SHA-256 of every session
cookie, so browsers stay signed in when the pedal restarts. Neither the password nor a usable cookie is in it.
Delete the file to go back to melon / melon.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

WEB_PATH = os.path.expanduser("~/.config/melon-pedald/web.json")
USER = "melon"
DEFAULT_PASSWORD = "melon"
MIN_LEN, MAX_LEN = 5, 128
ITERATIONS = 200_000
SESSION_DAYS = 90
MAX_SESSIONS = 12              # browsers signed in at once; the oldest is dropped
MAX_FAILS = 5                  # wrong passwords from one address before it has to wait
LOCK_SECONDS = 30


class TooManyTries(Exception):
    """Too many wrong passwords from this address. args[0] = seconds to wait."""


def _hash(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8", "surrogatepass"), bytes.fromhex(salt), iterations).hex()


def _digest(token):
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def check_new(password):
    """The new password, or ValueError saying what is wrong with it."""
    if not isinstance(password, str):
        raise ValueError("the password must be text")
    if len(password) < MIN_LEN:
        raise ValueError(f"the password needs at least {MIN_LEN} characters")
    if len(password) > MAX_LEN:
        raise ValueError(f"the password can have at most {MAX_LEN} characters")
    return password


class WebAuth:
    def __init__(self, path=WEB_PATH, iterations=ITERATIONS):
        self.path = path
        self.iterations = iterations
        self.lock = threading.Lock()
        self.hashing = threading.Lock()       # one password check at a time: logins can't load the pedal's CPU
        self.fails = {}                       # address -> [wrong tries, time of the last one]
        self.is_default = True
        self.sessions = {}                    # sha256(cookie) -> time signed in
        self.cred = None                      # {"salt", "hash", "iterations"}
        self._load()
        if self.cred is None:
            self.cred = self._make(DEFAULT_PASSWORD)

    def _make(self, password):
        salt = secrets.token_hex(16)
        return {"salt": salt, "hash": _hash(password, salt, self.iterations), "iterations": self.iterations}

    # ------------------------------------------------------------------ file
    def _load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            cred = {"salt": str(d["salt"]), "hash": str(d["hash"]), "iterations": int(d["iterations"])}
            bytes.fromhex(cred["salt"])
            sessions = {str(k): float(v) for k, v in d.get("sessions", {}).items()}
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"! could not read the web login ({e!r}); it is melon / melon again")
            return
        self.cred, self.sessions, self.is_default = cred, sessions, bool(d.get("default"))

    def _save(self, cred, sessions, is_default):
        """Raises OSError when it can't be written."""
        if not self.path:
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({**cred, "default": is_default, "sessions": sessions}, f, indent=1)
            f.flush()
            os.fsync(f.fileno())              # the pedal's plug is pulled without a shutdown
        os.replace(tmp, self.path)

    def _save_sessions(self):
        try:
            self._save(self.cred, self.sessions, self.is_default)
        except OSError as e:
            print(f"! web login: sessions not saved ({e}); browsers sign in again after a restart")

    # -------------------------------------------------------------- password
    def _verify(self, password):
        with self.hashing:
            cred = self.cred
            return hmac.compare_digest(_hash(password, cred["salt"], cred["iterations"]), cred["hash"])

    def check(self, password, addr=""):
        """True when it is the password. Raises TooManyTries after MAX_FAILS wrong ones from `addr`."""
        now = time.monotonic()
        with self.lock:
            self.fails = {a: f for a, f in self.fails.items() if now - f[1] < LOCK_SECONDS}
            n, last = self.fails.get(addr, (0, 0.0))
            if n >= MAX_FAILS:
                raise TooManyTries(int(LOCK_SECONDS - (now - last)) + 1)
            self.fails[addr] = [n + 1, now]      # counted before the check, so parallel tries count too
        ok = isinstance(password, str) and len(password) <= MAX_LEN and self._verify(password)
        if ok:
            with self.lock:
                self.fails.pop(addr, None)
        return ok

    def set_password(self, password, keep=None):
        """Change the password; signs out every browser but the one with cookie `keep`."""
        cred = self._make(check_new(password))
        with self.lock:
            sessions = {k: v for k, v in self.sessions.items() if keep and k == _digest(keep)}
            is_default = password == DEFAULT_PASSWORD
            try:
                self._save(cred, sessions, is_default)
            except OSError as e:
                raise ValueError(f"the password could not be saved ({e.strerror or e})")
            self.cred, self.sessions, self.is_default = cred, sessions, is_default
            self.fails.clear()

    # -------------------------------------------------------------- sessions
    def login(self, user, password, addr=""):
        """A new session cookie, or None for a wrong user / password. Raises TooManyTries."""
        ok = self.check(password, addr)
        if not ok or str(user).strip().lower() != USER:
            return None
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[_digest(token)] = time.time()
            for k in sorted(self.sessions, key=self.sessions.get)[:-MAX_SESSIONS]:
                del self.sessions[k]
            self._save_sessions()
        return token

    def valid(self, token):
        if not token:
            return False
        t = self.sessions.get(_digest(token))
        return t is not None and time.time() - t < SESSION_DAYS * 86400

    def logout(self, token):
        with self.lock:
            if token and self.sessions.pop(_digest(token), None) is not None:
                self._save_sessions()
