"""Audio recorder: records what the pedal sends to its outputs into WAV files ("takes").

Runs rec_worker.py as its own process (python3-jack-client + numpy, already on the pedal; jack-capture
is not packaged for Debian Trixie). It is given the pedal's output ports (system:playback_N) and follows
whatever is connected to them, so chain changes, block moves and bypass during a take are recorded as heard.

Files: /data/media/Recordings/take-0001.wav, take-0002.wav ... (48 kHz from JACK, 24-bit, 1 or 2 channels).
Falls back to ~/Recordings when /data/media is not there or not writable. Get them with SFTP or the
SMB share (\\\\melon-pedal\\Melon\\Recordings).
Stop = SIGINT. The WAV header is rewritten after every block, so a take cut by a power loss stays valid.
"""
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

REC_DIR = "/data/media/Recordings"
FALLBACK_DIR = os.path.expanduser("~/Recordings")
MIN_FREE = 500 * 1024 * 1024        # refuse to start below this much free space
LOG_PATH = "/tmp/melon-rec.log"
TAKE = re.compile(r"^take-(\d+)\.wav$")


class RecorderError(RuntimeError):
    pass


class Recorder:
    def __init__(self, folder=None, command=None, on_end=None):
        self.folder = folder
        self.command = command          # None = [python3, -m, melon_pedald.rec_worker]; tests pass a fake
        self.on_end = on_end          # called (message) when the recorder stops by itself
        self.proc = None
        self.file = None              # path of the take being recorded
        self.since = None             # time.time() at the start
        self.last = None              # (path, seconds) of the last finished take

    @property
    def on(self):
        return self.proc is not None

    def available(self):
        if self.command:
            return shutil.which(self.command[0]) is not None
        return all(importlib.util.find_spec(m) is not None for m in ("jack", "numpy"))

    def elapsed(self):
        return time.time() - self.since if self.on else 0.0

    def target_folder(self):
        for d in ([self.folder] if self.folder else [REC_DIR, FALLBACK_DIR]):
            try:
                os.makedirs(d, exist_ok=True)
            except OSError:
                continue
            if os.access(d, os.W_OK):
                return d
        raise RecorderError("no writable folder for recordings")

    def current_folder(self):
        """Where the takes are (without creating anything)."""
        if self.file:
            return os.path.dirname(self.file)
        if self.folder:
            return self.folder
        return REC_DIR if os.path.isdir(os.path.dirname(REC_DIR)) else FALLBACK_DIR

    @staticmethod
    def next_name(folder):
        n = 0
        for name in os.listdir(folder):
            m = TAKE.match(name)
            if m:
                n = max(n, int(m.group(1)))
        return f"take-{n + 1:04d}.wav"

    def start(self, ports):
        """Start recording the output ports (1 or 2 are used). Raises RecorderError."""
        if self.on:
            return self.file
        ports = [p for p in ports if p][:2]
        if not ports:
            raise RecorderError("no output ports to record")
        if not self.available():
            raise RecorderError("recording needs python3-jack-client and python3-numpy "
                                "(sudo apt install python3-jack-client python3-numpy)")
        folder = self.target_folder()
        free = shutil.disk_usage(folder).free
        if free < MIN_FREE:
            raise RecorderError(f"not enough free space for recording ({free // (1024 * 1024)} MB left)")
        path = os.path.join(folder, self.next_name(folder))
        base = self.command or [sys.executable, "-m", "melon_pedald.rec_worker"]
        cmd = list(base) + ["--bitdepth", "24", "--channels", str(len(ports))]
        for p in ports:
            cmd += ["--port", p]
        cmd.append(path)
        log = open(LOG_PATH, "w")
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True,     # Ctrl-C on the controller doesn't reach it
                                    cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        finally:
            log.close()
        time.sleep(0.3)
        if proc.poll() is not None:
            raise RecorderError(f"the recorder stopped at once: {self._log_tail()}")
        self.proc, self.file, self.since = proc, path, time.time()
        threading.Thread(target=self._watch, args=(proc,), daemon=True, name="rec-watch").start()
        return path

    def stop(self):
        """Stop and finish the WAV file. Returns (path, seconds) or None when not recording."""
        proc = self.proc
        if proc is None:
            return None
        path, secs = self.file, self.elapsed()
        self.proc = None                   # before the signal: the watcher sees a requested stop
        try:
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        except OSError:
            pass
        self.file = self.since = None
        self.last = (path, secs)
        return self.last

    def _watch(self, proc):
        proc.wait()
        if self.proc is proc:              # it ended without stop(): JACK went away, disk full, ...
            self.last = (self.file, self.elapsed())
            self.proc = self.file = self.since = None
            if self.on_end:
                self.on_end(f"recording stopped: {self._log_tail() or 'the recorder exited'}")

    @staticmethod
    def _log_tail():
        try:
            with open(LOG_PATH, errors="replace") as f:
                lines = [l.strip() for l in f if l.strip()]
            return lines[-1][:160] if lines else ""
        except OSError:
            return ""
