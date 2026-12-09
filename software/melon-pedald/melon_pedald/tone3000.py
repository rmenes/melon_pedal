"""TONE3000 files on the pedal: downloads asked for by the app, and which library file came from which tone.

The phone signs in to TONE3000 (OAuth with PKCE, in the app) and picks a tone and a model. It then asks the
pedal to fetch the file itself, over the pedal's own Wi-Fi internet connection (op "t3k_download" with the
model's download URL and the user's access token, which the pedal uses for that one download and never stores).
The file lands in the library:

    /data/media/NAM/TONE3000/<tone title>/<model name>.nam      (format nam / aida-x)
    /data/media/IR/TONE3000/<tone title>/<model name>.wav       (format ir)

and the library folder's hidden index (.tone3000.json, not part of the library list) remembers its tone and
model ids. Chain presets store those ids next to the file ("t3k" in the chain entry), so when a preset needs
a file that isn't on the pedal any more, the app can fetch it again (ev state "missing").
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

API = "https://www.tone3000.com/api/v1"
INDEX = ".tone3000.json"
FOLDER = "TONE3000"
MAX_BYTES = 200 * 1024 * 1024          # a model or IR file is far smaller; refuse anything bigger
T3K_HOST = "tone3000.com"             # the access token is only ever sent to this host (and its subdomains)
EXT = {"nam": "nam", "aida-x": "aidax", "ir": "wav"}
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_name(text, fallback="model"):
    """A file or folder name from a tone / model title."""
    name = _UNSAFE.sub("", str(text or "")).strip().strip(".")[:80].strip()
    return name or fallback


def kind_of(fmt):
    """TONE3000 format -> library ("NAM" / "IR"), or None."""
    fmt = str(fmt or "").lower()
    if fmt == "ir":
        return "IR"
    if fmt in ("nam", "aida-x"):
        return "NAM"
    return None


def _host(url):
    """Host of an https:// URL, or None (plain http is refused)."""
    m = re.match(r"https://([^/:?#]+)(:\d+)?(/|$)", str(url or ""))
    return m.group(1).lower() if m else None


def is_t3k(host):
    return bool(host) and (host == T3K_HOST or host.endswith("." + T3K_HOST))


class Tone3000:
    def __init__(self, libs, on_event=None, opener=None):
        self.libs = libs                     # {"NAM": library.Library, "IR": ...}
        self.on_event = on_event or (lambda msg: None)
        self.opener = opener or urllib.request.urlopen
        self.lock = threading.Lock()
        self.busy = {}                       # model id -> "downloading"

    # --- index: rel path -> {"tone_id", "model_id", "tone", "model"} ---------------------------
    def _index_path(self, kind):
        return os.path.join(str(self.libs[kind].root), INDEX)

    def index(self, kind):
        try:
            with open(self._index_path(kind), encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_index(self, kind, data):
        path = self._index_path(kind)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, path)

    def ids_of(self, kind, rel):
        """The TONE3000 ids of a library file, or None."""
        if not rel or kind not in self.libs:
            return None
        e = self.index(kind).get(rel)
        return {"tone_id": e.get("tone_id"), "model_id": e.get("model_id")} if isinstance(e, dict) else None

    def find(self, kind, model_id):
        """Library path of a downloaded model, or None."""
        for rel, e in self.index(kind).items():
            if isinstance(e, dict) and str(e.get("model_id")) == str(model_id):
                if self.libs[kind].index_of(rel) >= 0 or os.path.isfile(os.path.join(str(self.libs[kind].root), rel)):
                    return rel
        return None

    # --- download ----------------------------------------------------------------------------
    def target(self, kind, tone, name, ext):
        rel = f"{FOLDER}/{safe_name(tone, 'Tone')}/{safe_name(name)}.{ext}"
        return rel, os.path.join(str(self.libs[kind].root), *rel.split("/"))

    def download(self, req, on_done=None):
        """Start a download (op "t3k_download"). req: url, token, format, tone, name, tone_id, model_id.
        Runs on its own thread; events go to on_event; on_done(kind, rel, model_id) runs when the file is in the library."""
        kind = kind_of(req.get("format"))
        if kind is None:
            raise ValueError("only NAM, AIDA-X and IR tones can be used on the pedal")
        url, token = str(req.get("url") or ""), str(req.get("token") or "")
        if _host(url) is None:
            raise ValueError("not an https download address")
        mid = str(req.get("model_id") or "")
        with self.lock:
            if mid in self.busy:
                raise ValueError("that model is already downloading")
            self.busy[mid] = "downloading"
        ext = EXT.get(str(req.get("format")).lower(), "nam")
        rel, path = self.target(kind, req.get("tone"), req.get("name"), ext)
        threading.Thread(target=self._run, args=(kind, url, token, rel, path, req, mid, on_done),
                         daemon=True, name="t3k-download").start()
        return rel

    def _run(self, kind, url, token, rel, path, req, mid, on_done):
        msg = {"ev": "t3k", "model_id": mid, "tone_id": req.get("tone_id"), "path": rel, "kind": kind}
        self.on_event({**msg, "state": "downloading"})
        tmp = None
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            r = urllib.request.Request(url, headers={"User-Agent": "MelonPedal/0.6"})
            if token and is_t3k(_host(url)):
                # not sent on a redirect (e.g. to a storage host): only TONE3000 itself gets the token
                r.add_unredirected_header("Authorization", f"Bearer {token}")
            tmp = os.path.join(os.path.dirname(path), "." + os.path.basename(path) + ".part")
            n = 0
            with self.opener(r, timeout=60) as resp, open(tmp, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    n += len(chunk)
                    if n > MAX_BYTES:
                        raise ValueError("the file is too big")
                    f.write(chunk)
                f.flush()
                os.fsync(f.fileno())
            if n == 0:
                raise ValueError("empty download")
            os.replace(tmp, path)
            tmp = None
            idx = self.index(kind)
            idx[rel] = {"tone_id": req.get("tone_id"), "model_id": req.get("model_id"),
                        "tone": req.get("tone"), "model": req.get("name"), "time": time.strftime("%Y-%m-%d %H:%M")}
            self._save_index(kind, idx)
            self.libs[kind].refresh()
            print(f"  TONE3000: {rel} ({n // 1024} kB)")
            self.on_event({**msg, "state": "done", "bytes": n})
            if on_done:
                on_done(kind, rel, mid)
        except urllib.error.HTTPError as e:
            why = {401: "sign in to TONE3000 again", 403: "TONE3000 refused this download",
                   404: "the model is not on TONE3000 any more", 429: "too many requests: try again in a minute"}
            self.on_event({**msg, "state": "error", "msg": why.get(e.code, f"TONE3000 answered {e.code}")})
        except Exception as e:
            self.on_event({**msg, "state": "error", "msg": f"download failed: {e}"})
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            with self.lock:
                self.busy.pop(mid, None)
