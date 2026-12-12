"""Client of melon-mix (software/melon-mix): the output stage between the chain and the outputs.

melon-mix crossfades two stereo inputs (side A = the chain that plays, side B = the next one while a preset
changes) into the outputs, applies a master gain (preset level + scene trim) and measures peaks (clip indicator)
and loudness (level meter, level match: level_meter.py).
It is optional: without it the chain goes straight to the outputs, as before.

UDP text on 127.0.0.1:5603; see the top of melon-mix.c.
"""
import socket
import threading
import time

PORT = 5603
CLIENT = "melon-mix"
CLIP = 0.98                  # a peak at or above this (of full scale) counts as a clip
FADE_MS = 20                 # preset crossfade


class Mixer:
    def __init__(self, port=PORT, timeout=0.15):
        self.addr = ("127.0.0.1", port)
        self.timeout = timeout
        self.lock = threading.Lock()
        self.ok = False              # melon-mix answered the last ping
        self.side = 0                # 0 = A plays, 1 = B plays
        self.gain_db = 0.0
        self.version = 0             # melon-mix's protocol version (2 = has "levels": level meter)
        self._checked = 0.0
        self.on_change = None        # called with the new state when melon-mix comes or goes

    def _ask(self, text):
        """Send one command, return the answer ('' when melon-mix doesn't answer)."""
        with self.lock:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.settimeout(self.timeout)
                    s.sendto(text.encode(), self.addr)
                    return s.recv(256).decode(errors="replace").strip()
            except OSError:
                return ""

    def ping(self):
        reply = self._ask("ping").split()
        was = self.ok
        self.ok = len(reply) >= 2 and reply[0] == "pong" and reply[1] == CLIENT
        if self.ok:
            self.side = 1 if reply[-1] == "b" else 0
            self.version = int(reply[2]) if len(reply) >= 4 and reply[2].isdigit() else 1
        self._checked = time.monotonic()
        if self.ok != was:
            print("melon-mix: " + ("connected (crossfades, scene level, clip meter)" if self.ok else
                                   "not running: chain goes straight to the outputs"))
            if self.on_change:
                self.on_change(self.ok)
        return self.ok

    def available(self, max_age=5.0):
        if time.monotonic() - self._checked > max_age:
            self.ping()
        return self.ok

    # --- JACK ports -----------------------------------------------------------------------------
    @staticmethod
    def inputs(side, n=2):
        return [f"{CLIENT}:{'ab'[side]}_{i + 1}" for i in range(n)]

    @staticmethod
    def outputs(n=2):
        return [f"{CLIENT}:out_{i + 1}" for i in range(n)]

    @staticmethod
    def meters(n=2):
        return [f"{CLIENT}:in_{i + 1}" for i in range(n)]

    # --- commands ---------------------------------------------------------------------------------
    def fade_to(self, side, ms=FADE_MS):
        if self._ask(f"fade {'ab'[side]} {int(ms)}") == "ok":
            self.side = side
            return True
        self._lost()
        return False

    def gain(self, db, ms=0):
        db = max(-120.0, min(12.0, float(db)))
        if self._ask(f"gain {db:.2f} {int(ms)}") == "ok":
            self.gain_db = db
            return True
        self._lost()
        return False

    def _lost(self):
        """No answer: check again now (so the chain goes back to the outputs if melon-mix is gone)."""
        if self.ok and not self.ping():
            pass

    def peaks(self):
        """{"in": [p1, p2], "out": [p1, p2]} since the last call, or None."""
        parts = self._ask("peaks").split()
        if len(parts) < 5 or parts[0] != "peaks":
            return None
        try:
            v = [float(x) for x in parts[1:5]]
        except ValueError:
            return None
        return {"in": v[:2], "out": v[2:4]}


    @property
    def has_levels(self):
        return self.ok and self.version >= 2

    def levels(self):
        """{"in": [ms1, ms2], "out": [ms1, ms2], "frames": n}: mean squares since the last call, or None
        (no answer, or a melon-mix older than "levels")."""
        parts = self._ask("levels").split()
        if len(parts) < 6 or parts[0] != "levels":
            return None
        try:
            v = [float(x) for x in parts[1:5]]
            frames = int(parts[5])
        except ValueError:
            return None
        return {"in": v[:2], "out": v[2:4], "frames": frames}


class ClipWatch:
    """Polls melon-mix's peaks and calls on_clip(where) ("in" / "out") at most every `hold` seconds per side."""

    def __init__(self, mixer, on_clip, interval=0.1, hold=1.0, inputs_used=lambda: 2):
        self.mixer = mixer
        self.on_clip = on_clip
        self.interval = interval
        self.hold = hold
        self.inputs_used = inputs_used
        self.last = {"in": 0.0, "out": 0.0}
        self.counts = {"in": 0, "out": 0}
        self.meter = None            # level_meter.LevelMeter: gets every reading (peaks + loudness) while it wants

    def check(self, peaks, now=None):
        """One reading (also used by the tests). Returns the sides that clipped."""
        now = time.monotonic() if now is None else now
        hit = []
        if not peaks:
            return hit
        n_in = max(1, min(2, self.inputs_used()))
        for where, vals in (("in", peaks["in"][:n_in]), ("out", peaks["out"])):
            if max(vals) >= CLIP:
                self.counts[where] += 1
                if now - self.last[where] >= self.hold:
                    self.last[where] = now
                    hit.append(where)
        for where in hit:
            self.on_clip(where)
        return hit

    def start(self):
        def loop():
            while True:
                time.sleep(self.interval)
                if not self.mixer.ok:
                    time.sleep(1.0)
                    self.mixer.available(max_age=2.0)
                    continue
                try:
                    peaks = self.mixer.peaks()
                    if peaks is None:
                        self.mixer.ping()        # gone? then the pedal routes around it
                    self.check(peaks)
                    if peaks is not None and self.meter is not None and self.meter.wants():
                        self.meter.feed(peaks, self.mixer.levels())
                except Exception as e:        # never let the meter stop the pedal
                    print(f"! clip watch: {e!r}")
        threading.Thread(target=loop, daemon=True, name="clip-watch").start()
