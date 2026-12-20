"""Player (looper): plays one of the recorder's takes into the outputs, once or in a loop, from a footswitch,
a MIDI controller or the app.

- The take is chosen in the app (Recordings) and read into memory by the player process at once, so a
  footswitch press starts it in the next JACK period. The choice, the mode (once / loop) and the level are
  kept in ~/.config/melon-pedald/player.json, so the pedal comes back with the take ready.
- Runs play_worker.py as its own process (python3-jack-client + numpy), started the first time it is needed,
  and again if it stops (JACK restart). Its outputs go straight to the playback ports, beside the chain.
- Takes are the WAV files of the Recordings folder (recorder.py), also ones copied there over SMB / SFTP.
"""
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time

PLAYER_PATH = os.path.expanduser("~/.config/melon-pedald/player.json")
LOG_PATH = "/tmp/melon-play.log"
MODES = ("once", "loop")
LEVEL_MIN, LEVEL_MAX = -40.0, 6.0


class PlayerError(RuntimeError):
    pass


class Player:
    def __init__(self, folder_fn, ports_fn, path=PLAYER_PATH, command=None, on_event=None):
        self.folder_fn = folder_fn     # -> the Recordings folder (recorder.current_folder)
        self.ports_fn = ports_fn       # -> the pedal's playback ports now
        self.path = path
        self.command = command         # None = [python3, -m, melon_pedald.play_worker]; tests pass a fake
        self.on_event = on_event       # called (kind, text): "state" (playing / loaded changed) or "error"
        self.file = None               # chosen take (name in the Recordings folder)
        self.mode = "loop"
        self.level = 0.0               # dB
        self.playing = False
        self.play_mode = None          # mode of the play that runs now
        self.since = None              # time.monotonic() at the start of the play
        self.seconds = None            # length of the loaded take (None = not loaded yet / failed)
        self.cut = False               # the take is longer than the player keeps (only its start plays)
        self.error = ""
        self.proc = None
        self.lock = threading.RLock()
        self._ports = None
        self.load()

    # --- settings ---------------------------------------------------------------------------------
    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            print(f"! could not read the player settings ({e})")
            return
        if isinstance(data, dict):
            if isinstance(data.get("file"), str) and safe_name(data["file"]):
                self.file = data["file"]
            if data.get("mode") in MODES:
                self.mode = data["mode"]
            try:
                self.level = clamp_level(data.get("level", 0.0))
            except (TypeError, ValueError):
                pass

    def save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"file": self.file, "mode": self.mode, "level": self.level}, f)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"! could not save the player settings ({e})")

    # --- state ------------------------------------------------------------------------------------
    def available(self):
        if self.command:
            return True
        return all(importlib.util.find_spec(m) is not None for m in ("jack", "numpy"))

    def file_path(self):
        return os.path.join(self.folder_fn(), self.file) if self.file else None

    def position(self):
        """Seconds into the take now (wraps in a loop)."""
        if not self.playing or self.since is None:
            return 0.0
        t = time.monotonic() - self.since
        if self.seconds:
            t = t % self.seconds if self.play_mode == "loop" else min(t, self.seconds)
        return t

    def to_dict(self):
        return {"available": self.available(), "file": self.file, "mode": self.mode, "level": self.level,
                "playing": self.playing, "play_mode": self.play_mode if self.playing else None,
                "pos": round(self.position(), 2), "seconds": self.seconds, "cut": self.cut,
                "error": self.error}

    # --- actions ----------------------------------------------------------------------------------
    def start(self):
        """Start the player process and load the chosen take (at controller start: the footswitch is ready)."""
        with self.lock:
            if self.file and self.available():
                try:
                    self._ensure()
                except PlayerError as e:
                    print(f"! player: {e}")

    def select(self, name):
        """Choose a take (None = none). Loads it at once."""
        with self.lock:
            if name is not None:
                if not safe_name(name) or not os.path.isfile(os.path.join(self.folder_fn(), name)):
                    raise PlayerError(f"{name} is not on the pedal")
            if self.playing:
                self.stop()
            self.file, self.seconds, self.cut, self.error = name, None, False, ""
            self.save()
            if name is None:
                if self.proc:
                    self._send("unload")
                return
            if self.proc:
                self._send(f"load {self.file_path()}")
            else:
                self._ensure()

    def set_mode(self, mode):
        if mode not in MODES:
            raise PlayerError("mode must be once or loop")
        with self.lock:
            self.mode = mode
            self.save()

    def set_level(self, db):
        with self.lock:
            self.level = clamp_level(db)
            self.save()
            if self.proc:
                self._send(f"gain {self.level:g}")

    def play(self, mode=None):
        """Start the chosen take from the top (mode None = the setting). Raises PlayerError."""
        with self.lock:
            if mode is not None and mode not in MODES:
                raise PlayerError("mode must be once or loop")
            if not self.file:
                raise PlayerError("Player: choose a take first (app: Recordings)")
            if not self.available():
                raise PlayerError("the player needs python3-jack-client and python3-numpy")
            self._ensure()
            self._sync_ports()
            mode = mode or self.mode
            self._send(f"play {mode}")
            self.playing, self.play_mode, self.since = True, mode, time.monotonic()
            self.error = ""
            return mode

    def stop(self):
        with self.lock:
            if self.proc:
                self._send("stop")
            was = self.playing
            self.playing, self.since = False, None
            return was

    def toggle(self, mode=None):
        """Play / stop. Returns True when it started."""
        with self.lock:
            if self.playing:
                self.stop()
                return False
            self.play(mode)
            return True

    def ports_changed(self):
        with self.lock:
            if self.proc:
                self._sync_ports()

    def file_deleted(self, name):
        with self.lock:
            if name and name == self.file:
                self.select(None)

    def close(self):
        with self.lock:
            proc, self.proc = self.proc, None
            self.playing = False
        if proc:
            try:
                proc.stdin.close()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()

    # --- the player process -----------------------------------------------------------------------
    def _ensure(self):
        if self.proc and self.proc.poll() is None:
            return
        base = self.command or [sys.executable, "-m", "melon_pedald.play_worker"]
        log = open(LOG_PATH, "w")
        try:
            proc = subprocess.Popen(base, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
                                    bufsize=1, start_new_session=True,
                                    cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        except OSError as e:
            raise PlayerError(f"the player could not start: {e}")
        finally:
            log.close()
        self.proc, self._ports = proc, None
        threading.Thread(target=self._read, args=(proc,), daemon=True, name="player").start()
        self._sync_ports()
        self._send(f"gain {self.level:g}")
        if self.file:
            self.seconds = None
            self._send(f"load {self.file_path()}")

    def _sync_ports(self):
        ports = [p for p in (self.ports_fn() or []) if p][:2]
        if ports != self._ports:
            self._ports = ports
            self._send("ports " + " ".join(ports))

    def _send(self, line):
        proc = self.proc
        if proc is None:
            return
        try:
            proc.stdin.write(line + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass                          # it died: the reader thread reports it

    def _read(self, proc):
        """Answers of the player process. Events go out after the lock is released (the pedal takes its own
        lock in them, and holds it while it calls the player)."""
        for line in proc.stdout:
            kind, _, arg = line.strip().partition(" ")
            event = None
            with self.lock:
                if self.proc is not proc:
                    return
                if kind == "loaded":
                    parts = arg.split()
                    self.seconds = float(parts[0]) if parts else None
                    self.cut = "cut" in parts
                    event = ("state", f"Player: {self.file} ready"
                             + (" (only its first 5 minutes play)" if self.cut else ""))
                elif kind == "ended":
                    late = (self.playing and self.since is not None and self.seconds
                            and time.monotonic() - self.since < self.seconds - 0.5)
                    if not late:              # (late = the end of an earlier play, a new one already runs)
                        self.playing, self.since = False, None
                        event = ("state", "")
                elif kind == "error":
                    self.error = arg
                    if arg.startswith("no file") or "WAV" in arg or "empty" in arg or "not a" in arg:
                        self.playing, self.since = False, None
                    event = ("error", f"Player: {arg}")
            if event:
                self._event(*event)
        proc.wait()
        with self.lock:
            mine = self.proc is proc
            if mine:                          # it ended by itself: JACK went away, crash
                self.proc, self.playing, self.since, self.seconds = None, False, None, None
        if mine:
            self._event("error", "Player stopped (JACK restarted?): press again to start it")

    def _event(self, kind, text):
        if self.on_event:
            try:
                self.on_event(kind, text)
            except Exception as e:
                print(f"! player event: {e!r}")


def clamp_level(db):
    return max(LEVEL_MIN, min(LEVEL_MAX, round(float(db), 1)))


def safe_name(name):
    from .rec_server import NAME
    return bool(NAME.match(str(name)))
