"""Starts and stops Melon Arcade (software/melon-arcade), the NES / SNES / Genesis launcher, as its own process.

The pedal only: offers "Melon Arcade" in the browser's Games tab when the arcade is installed, starts it on
the UI cores (0-1) with the current playback ports and screen theme, switches melon-display to its frames,
and stops it again (knob 1 press, the tuner, a preset change from the app or MIDI, or the arcade quitting by
itself). While it runs, the knobs and the game controller belong to the arcade; the footswitch still
bypasses, and holding it opens the tuner (which ends the arcade).

Easy to remove: delete the arcade folder (/opt/melon-arcade) and the entry is gone. Nothing else changes.
"""
import os
import signal
import subprocess
import sys
import threading

DIRS = [os.environ.get("MELON_ARCADE_DIR", ""), "/opt/melon-arcade", os.path.expanduser("~/melon-arcade")]
FRAME = "/dev/shm/melon-arcade.fb"
GAME = ("arcade", "Melon Arcade", "turn = NES · SNES · Genesis")


def installed():
    """The folder holding melon_arcade/, or None."""
    for d in DIRS:
        if d and os.path.isfile(os.path.join(d, "melon_arcade", "__main__.py")):
            return d
    return None


class Arcade:
    def __init__(self, pedal):
        self.pedal = pedal
        self.proc = None

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        """Start it (True), or False when it isn't installed or can't start."""
        folder = installed()
        if folder is None or self.running:
            return False
        p = self.pedal
        cmd = [sys.executable, "-m", "melon_arcade", "--playback", ",".join(p.playback),
               "--theme", getattr(p.hw, "theme", "watermelon"), "--fb", FRAME]
        try:
            self.proc = subprocess.Popen(cmd, cwd=folder, preexec_fn=_ui_cores)
        except OSError as e:
            print(f"! Melon Arcade: {e}")
            self.proc = None
            return False
        proc = self.proc
        threading.Thread(target=self._watch, args=(proc,), daemon=True, name="arcade-watch").start()
        return True

    def _watch(self, proc):
        code = proc.wait()
        if code not in (0, -signal.SIGTERM):
            print(f"! Melon Arcade ended with code {code}")
        self.pedal.safely(self.pedal.arcade_ended, proc)

    def stop(self):
        """Ask it to save and leave (SIGTERM), then make sure it is gone."""
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


def _ui_cores():
    try:
        os.sched_setaffinity(0, {0, 1})
        os.nice(2)
    except (AttributeError, OSError):
        pass
