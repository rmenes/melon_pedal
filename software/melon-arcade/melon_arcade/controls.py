"""The pedal's own controls as a game controller, for games played without a pad (Doom).

melon-pedald sends the knobs and the footswitch over a socket (Link); Knobs turns them into RetroPad buttons
and sticks. A knob only gives clicks, so each click holds its direction for a moment: keep turning = keep going.

    knob 1  turn = look left / right      press = quit the arcade (melon-pedald does that)
    knob 2  turn = walk (right = forward) press = the game's menu
    knob 3  turn = step sideways          press = Melon Arcade menu
    knob 4  turn = weapon                 press = open doors, use / choose
    footswitch = fire (hold: keeps firing)   footswitch 2 = open doors, use
"""
import json
import socket
import threading

from . import libretro as lr

WALK_FRAMES = 15               # how long one click of knob 2 / 3 walks (60 frames per second)
TURN_FRAMES = 3                # how long one click of knob 1 turns
TURN_MAX = 24                  # a fast spin never turns on for longer than this
PULSE = 4                      # a button pressed for a moment (weapon change)
FULL = 32767


class Knobs:
    """Fed by the link's thread, read by the emulator through bits() / analog(); frame() after every frame."""

    def __init__(self):
        self.lock = threading.Lock()
        self.release()

    def release(self):
        with self.lock:
            self.held = 0              # buttons down now
            self.left = {}             # button -> frames it stays down
            self.gap = set()           # buttons up for one frame, so that every click counts in a menu
            self.look = 0              # frames still to turn (+ = right)
            self.side = 0              # frames still to step sideways

    def turn(self, k, clicks, accel=1):
        if not clicks:
            return
        n = abs(clicks) * max(1, accel)
        way = 1 if clicks > 0 else -1
        with self.lock:
            if k == 0:
                same = self.look * way > 0
                self.look = way * min(TURN_MAX, (abs(self.look) if same else 0) + TURN_FRAMES * n)
            elif k == 1:
                on, off = (lr.UP, lr.DOWN) if way > 0 else (lr.DOWN, lr.UP)
                self._pulse(on, WALK_FRAMES, off)
            elif k == 2:
                self.side = way * WALK_FRAMES
            elif k == 3:
                on, off = (lr.R, lr.L) if way > 0 else (lr.L, lr.R)
                self._pulse(on, PULSE, off)

    def _pulse(self, button, frames, opposite=None):
        self.left.pop(opposite, None)
        if button in self.left:
            self.gap.add(button)
        self.left[button] = frames

    def press(self, k, down):
        button = {1: lr.START, 3: lr.B}.get(k)
        if button is not None:
            self.hold(button, down)

    def foot(self, n, down):
        self.hold(lr.R2 if n == 1 else lr.B, down)

    def hold(self, button, down):
        with self.lock:
            if down:
                self.held |= 1 << button
                self.left[button] = PULSE          # a quick tap still lasts long enough to be seen
            else:
                self.held &= ~(1 << button)

    def bits(self):
        with self.lock:
            out = self.held
            for b in self.left:
                if b not in self.gap:
                    out |= 1 << b
            return out

    def analog(self, stick, axis):
        if axis != 0:
            return 0
        v = self.side if stick == 0 else self.look
        return FULL if v > 0 else -FULL if v < 0 else 0

    def frame(self):
        with self.lock:
            self.gap.clear()
            self.left = {b: n - 1 for b, n in self.left.items() if n > 1}
            self.look -= (self.look > 0) - (self.look < 0)
            self.side -= (self.side > 0) - (self.side < 0)


class Link:
    """The socket to melon-pedald (--link FD), one JSON object per line. Without it (fd None) nothing happens.

    in:   {"turn": knob, "d": clicks, "a": accel} · {"press": knob, "down": bool} · {"foot": 1 / 2, "down": bool}
    out:  {"mute": bool, "foot": bool}   guitar muted; the footswitch belongs to the game
    """

    def __init__(self, fd=None, on_message=None):
        self.sock = socket.socket(fileno=fd) if fd is not None else None
        self.on_message = on_message or (lambda m: None)

    def start(self):
        if self.sock is not None:
            threading.Thread(target=self._read, daemon=True, name="arcade-link").start()

    def _read(self):
        try:
            for line in self.sock.makefile("r", encoding="utf-8"):
                try:
                    self.on_message(json.loads(line))
                except Exception as e:
                    print(f"! arcade link: {e!r}", flush=True)
        except OSError:
            pass

    def send(self, **msg):
        if self.sock is not None:
            try:
                self.sock.sendall((json.dumps(msg) + "\n").encode())
            except OSError:
                pass
