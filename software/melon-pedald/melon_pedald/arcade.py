"""Starts and stops Melon Arcade (software/melon-arcade), the NES / SNES / Genesis / Doom launcher, as its own process.

The pedal only: offers "Melon Arcade" in the browser's Games tab when the arcade is installed, starts it on
the UI cores (0-1) with the current playback ports and screen theme, switches melon-display to its frames,
and stops it again (knob 1 press, the tuner, a preset change from the app or MIDI, or the arcade quitting by
itself). While it runs, the knobs and the game controller belong to the arcade; the footswitch still
bypasses, and holding it opens the tuner (which ends the arcade).

The two talk over a socket, one JSON object per line: the pedal passes on the knobs and the footswitch, and
the arcade says when a game (Doom) wants the guitar muted and the footswitch for itself ("mute", "foot").
The guitar always comes back when the game or the arcade ends, whatever way it ends.

Easy to remove: delete the arcade folder (/opt/melon-arcade) and the entry is gone. Nothing else changes.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading

DIRS = [os.environ.get("MELON_ARCADE_DIR", ""), "/opt/melon-arcade", os.path.expanduser("~/melon-arcade")]
FRAME = "/dev/shm/melon-arcade.fb"
GAME = ("arcade", "Melon Arcade", "turn = NES · SNES · Genesis · Doom")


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
        self.sock = None
        self.mute = False            # the game wants the guitar muted
        self.foot = False            # the game uses the footswitch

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
        ours, theirs = socket.socketpair()
        cmd += ["--link", str(theirs.fileno())]
        try:
            self.proc = subprocess.Popen(cmd, cwd=folder, preexec_fn=_ui_cores, pass_fds=(theirs.fileno(),))
        except OSError as e:
            print(f"! Melon Arcade: {e}")
            self.proc = None
            ours.close()
            return False
        finally:
            theirs.close()
        ours.settimeout(0.2)         # sending never holds up the pedal
        self.sock = ours
        proc = self.proc
        threading.Thread(target=self._listen, args=(proc, ours), daemon=True, name="arcade-link").start()
        threading.Thread(target=self._watch, args=(proc,), daemon=True, name="arcade-watch").start()
        return True

    def _watch(self, proc):
        code = proc.wait()
        if code not in (0, -signal.SIGTERM):
            print(f"! Melon Arcade ended with code {code}")
        self.pedal.safely(self.pedal.arcade_ended, proc)

    def _listen(self, proc, sock):
        buf = b""
        while True:
            try:
                data = sock.recv(4096)
            except TimeoutError:
                continue
            except OSError:
                return
            if not data:
                return
            *lines, buf = (buf + data).split(b"\n")
            for line in lines:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                self.pedal.safely(self._message, proc, msg)

    def _message(self, proc, msg):
        if proc is self.proc:                    # not a late message of an arcade that was stopped
            self.foot = bool(msg.get("foot"))
            self.set_mute(bool(msg.get("mute")))

    def set_mute(self, on):
        if on != self.mute:
            self.mute = on
            print("*** game: guitar muted ***" if on else "*** game over: guitar on ***")
            self.pedal.route()

    def send(self, **msg):
        """A knob or the footswitch, for the arcade."""
        if self.sock is not None:
            try:
                self.sock.sendall((json.dumps(msg) + "\n").encode())
            except OSError:
                pass

    def closed(self):
        """The arcade is gone (or going): the guitar and the footswitch are the pedal's again."""
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)  # ends _listen
            except OSError:
                pass
            sock.close()
        self.foot = False
        self.set_mute(False)

    def stop(self):
        """Ask it to save and leave (SIGTERM), then make sure it is gone."""
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.closed()


def _ui_cores():
    try:
        os.sched_setaffinity(0, {0, 1})
        os.nice(2)
    except (AttributeError, OSError):
        pass
