"""Game controller (8BitDo Ultimate C 2.4 GHz and other X-input pads) as a remote for the pedal and its games.

Read straight from the Linux input device (/dev/input/event*, kernel driver xpad): no extra Python package.
Plug the dongle in or pull it out at any time: it is looked for once a second. The pedald user must be in
the "input" group (Raspberry Pi OS users are). The LCD header shows PAD while one is connected.

Fixed mapping (docs/gamepad.md):

  Play screen   D-pad left/right = previous / next preset    D-pad up/down = previous / next block
                A = selected block on/off   B = bypass   X = tuner   Y / RB = next knob page   LB = previous page
                left stick up/down = parameter 1, right stick up/down = parameter 2,
                left stick left/right = parameter 3, right stick left/right = parameter 4
                (hold LT = fine, hold RT = fast)      Start = browser    Home = play screen from anywhere
  Tuner         left stick = tuning   A / B / X / Home = leave
  Browser       D-pad up/down = move (held: repeats)   D-pad left/right = plugins tab: family, other tabs: 6 rows
                A = choose (knob 4)   X = knob 3 action (add block / overwrite)   B = back   LB / RB = tab
  Save          D-pad left/right = cursor   up/down = character   LB / RB = slot   A = save   B = cancel
  MIDI mapping  D-pad up/down = line   left/right = change it   A = save   X twice = delete   B = cancel
  File browser  D-pad up/down = move   A = open / choose   B = up a folder / back
  Games         D-pad or left stick = move / steer   A = start / launch (Tempest: zapper)
                B / Start = pause   Select / Home = quit
"""
import fcntl
import os
import select
import struct
import threading
import time

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
BTN_A, BTN_B, BTN_X, BTN_Y = 304, 305, 307, 308
BTN_LB, BTN_RB, BTN_SELECT, BTN_START, BTN_HOME = 310, 311, 314, 315, 316
BTN_DPAD = {544: (0, -1), 545: (0, 1), 546: (-1, 0), 547: (1, 0)}     # pads that send the D-pad as buttons
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y = 0, 1, 2, 3, 4, 5, 16, 17
NAMES = {BTN_A: "a", BTN_B: "b", BTN_X: "x", BTN_Y: "y", BTN_LB: "lb", BTN_RB: "rb",
         BTN_SELECT: "select", BTN_START: "start", BTN_HOME: "home"}

EVENT = struct.Struct("llHHi")          # struct input_event on this machine (24 bytes on 64-bit)
DEAD = 0.22                             # stick dead zone
STICK_RATE = 16.0                       # parameter clicks per second at full tilt
REPEAT_AFTER, REPEAT_EVERY = 0.35, 0.08
TICK = 1 / 30
# stick axis -> knob (parameter on the page): left up/down = 1, right up/down = 2, left l/r = 3, right l/r = 4
STICK_KNOB = {ABS_Y: 0, ABS_RY: 1, ABS_X: 2, ABS_RX: 3}


def _ioc_absinfo(code):
    return (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + code)     # EVIOCGABS(code)


def find_pads(proc="/proc/bus/input/devices"):
    """[(event path, name)] of the game controllers (joystick handler + an A button)."""
    try:
        with open(proc) as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return []
    bits = struct.calcsize("l") * 8
    found = []
    for b in blocks:
        name, handlers, keys = "", [], []
        for line in b.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].split()
            elif line.startswith("B: KEY="):
                keys = line.split("=", 1)[1].split()
        ev = next((h for h in handlers if h.startswith("event")), None)
        if not ev or not any(h.startswith("js") for h in handlers) or not keys:
            continue
        word, bit = divmod(BTN_A, bits)
        try:
            has_a = int(keys[len(keys) - 1 - word], 16) >> bit & 1
        except (IndexError, ValueError):
            has_a = 0
        if has_a:
            found.append((f"/dev/input/{ev}", name))
    return found


class Gamepad:
    """Turns pad events into pedal actions. `call(fn, *args)` runs them under the pedal lock."""

    def __init__(self, pedal, call=None, finder=find_pads):
        self.pedal = pedal
        self.call = call or pedal.safely
        self.finder = finder
        self.name = None
        self.ranges = {}
        self.reset()

    def reset(self):
        self.axes = {}                  # code -> -1..1 (sticks), 0..1 (triggers), -1/0/1 (hat)
        self.hat = [0, 0]
        self.held = None                # (dx, dy, next repeat time) of the D-pad in menus
        self.acc = {k: 0.0 for k in STICK_KNOB}
        self.sent_pad = (0.0, 0.0)

    # ------------------------------------------------------------ device
    def start(self):
        threading.Thread(target=self._run, daemon=True, name="gamepad").start()

    def _run(self):
        while True:
            pads = self.finder()
            if not pads:
                time.sleep(1.0)
                continue
            path, name = pads[0]
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as e:
                print(f"! game controller {name}: {e} (is the user in the 'input' group?)")
                time.sleep(5.0)
                continue
            self._ranges(fd)
            self.connected(name)
            try:
                self._read(fd)
            except OSError:
                pass
            finally:
                os.close(fd)
                self.connected(None)

    def _ranges(self, fd):
        self.ranges = {}
        for code in (ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y):
            buf = bytearray(24)
            try:
                fcntl.ioctl(fd, _ioc_absinfo(code), buf)
                _, lo, hi, _, _, _ = struct.unpack("6i", buf)
                if hi > lo:
                    self.ranges[code] = (lo, hi)
            except OSError:
                pass

    def _read(self, fd):
        last = time.monotonic()
        while True:
            r, _, _ = select.select([fd], [], [], TICK)
            if r:
                data = os.read(fd, EVENT.size * 64)
                if not data:
                    raise OSError("controller gone")
                for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                    _, _, typ, code, value = EVENT.unpack_from(data, i)
                    self.event(typ, code, value)
            now = time.monotonic()
            if now - last >= TICK:
                self.tick(now, now - last)
                last = now

    def connected(self, name):
        self.name = name
        self.reset()
        print(f"game controller: {name}" if name else "game controller: gone")
        self.call(self._show_connected, bool(name))

    def _show_connected(self, on):
        p = self.pedal
        p.display.pad(on)
        if not on and p.mode == "game":
            p.display.game("pad", x=0.0, y=0.0)

    # ------------------------------------------------------------ events
    def norm(self, code, value):
        lo, hi = self.ranges.get(code, (0, 255) if code in (ABS_Z, ABS_RZ) else
                                 (-1, 1) if code in (ABS_HAT0X, ABS_HAT0Y) else (-32768, 32767))
        if code in (ABS_Z, ABS_RZ):
            return max(0.0, min(1.0, (value - lo) / (hi - lo)))
        if code in (ABS_HAT0X, ABS_HAT0Y):
            return float(max(-1, min(1, value)))
        mid, half = (lo + hi) / 2, (hi - lo) / 2
        v = max(-1.0, min(1.0, (value - mid) / half))
        if abs(v) < DEAD:
            return 0.0
        return (abs(v) - DEAD) / (1 - DEAD) * (1 if v > 0 else -1)

    def event(self, typ, code, value):
        if self.pedal.mode == "arcade":            # Melon Arcade reads the pad itself
            return
        if typ == EV_ABS:
            v = self.norm(code, value)
            self.axes[code] = v
            if code in (ABS_HAT0X, ABS_HAT0Y):
                self.dpad(int(self.axes.get(ABS_HAT0X, 0)), int(self.axes.get(ABS_HAT0Y, 0)))
            elif self.pedal.mode == "game":
                self.game_pad()
        elif typ == EV_KEY:
            if code in BTN_DPAD:
                dx, dy = BTN_DPAD[code]
                if value:
                    self.dpad(dx, dy)
                elif (dx, dy) == tuple(self.hat):
                    self.dpad(0, 0)
            elif value == 1 and code in NAMES:
                self.call(self.button, NAMES[code])

    def dpad(self, dx, dy):
        if [dx, dy] == self.hat:
            return
        self.hat = [dx, dy]
        if self.pedal.mode == "game":
            return self.game_pad()
        if dx or dy:
            self.call(self.direction, dx, dy)
            self.held = (dx, dy, time.monotonic() + REPEAT_AFTER)
        else:
            self.held = None

    def game_pad(self):
        x = self.hat[0] or self.axes.get(ABS_X, 0.0)
        y = self.hat[1] or self.axes.get(ABS_Y, 0.0)
        q = (round(x, 1), round(y, 1))
        if q != self.sent_pad:
            self.sent_pad = q
            self.call(lambda: self.pedal.display.game("pad", x=q[0], y=q[1]))

    def tick(self, now, dt):
        p = self.pedal
        if p.mode == "game":
            return
        if self.held and now >= self.held[2] and p.mode != "play":    # D-pad held in a list: repeat
            dx, dy, _ = self.held
            if dy:
                self.call(self.direction, dx, dy)
            self.held = (dx, dy, now + REPEAT_EVERY)
        fine = self.axes.get(ABS_Z, 0.0) > 0.5
        fast = self.axes.get(ABS_RZ, 0.0) > 0.5
        for code, k in STICK_KNOB.items():
            v = self.axes.get(code, 0.0)
            if code in (ABS_Y, ABS_RY):
                v = -v                                    # stick up = more
            if not v:
                self.acc[code] = 0.0
                continue
            rate = STICK_RATE * v * abs(v) * (0.3 if fine else 1.0)
            self.acc[code] += rate * dt
            n = int(self.acc[code])
            if n:
                self.acc[code] -= n
                accel = 4 if fast else (2 if abs(v) > 0.9 and not fine else 1)
                if p.tuner_block is not None and k != 0:
                    continue
                self.call(p.step, k, n, accel)

    # ------------------------------------------------------------ actions (under the pedal lock)
    def button(self, b):
        p = self.pedal
        if p.wake():                    # the screen was asleep: this only wakes it
            return
        if p.mode == "game":
            if b in ("select", "home"):
                return p.leave_game()
            if b == "a":
                return p.display.game("press", k=3, btn="a")
            if b in ("b", "start"):
                return p.display.game("press", k=1)
            return
        if p.tuner_block is not None:
            if b in ("a", "b", "x", "home"):
                p.exit_tuner()
            return
        if b == "home":
            if p.mode != "play":
                p.fb = None
                p.back()
            return
        if p.mode == "play":
            if b == "a" and p.chain:
                p.block_on(p.cur)
            elif b == "b":
                p.set_bypass(not p.bypassed)
            elif b == "x":
                p.enter_tuner()
            elif b in ("y", "rb", "lb"):
                p.page = (p.page + (-1 if b == "lb" else 1)) % p.pages
                p.release_knobs()
                p.show_page()
            elif b == "start":
                p.open_browser()
            return
        if p.mode == "browse":
            if b == "a":
                p.menu_press(3)
            elif b == "x":
                p.menu_press(2)
            elif b in ("b", "start", "select"):
                p.menu_press(0)
            elif b in ("lb", "rb"):
                p.switch_tab(-1 if b == "lb" else 1)
        elif p.mode == "midi":
            if b == "a":
                p.menu_press(3)
            elif b == "x":
                p.menu_press(2)
            elif b in ("b", "select"):
                p.menu_press(0)
        elif p.mode == "files":
            if b == "a":
                p.files_press(p.fb["k"])
            elif b in ("b", "select"):
                p.files_press(p.fb["back"])
        elif p.mode == "save":
            if b == "a":
                p.menu_press(3)
            elif b in ("b", "select"):
                p.menu_press(0)
            elif b in ("lb", "rb"):
                p.step(2, -1 if b == "lb" else 1)

    def direction(self, dx, dy):
        p = self.pedal
        if p.wake():
            return
        if p.tuner_block is not None:
            if dx:
                p.tuner_step(dx)
            return
        if p.mode == "play":
            if dx:
                p.step_preset(dx)
            elif dy and len(p.chain) > 1:
                p.select_block((p.cur + dy) % len(p.chain))
        elif p.mode == "browse":
            if dy:
                p.step(0, dy)
            elif dx:
                p.jump_rows(dx)
        elif p.mode == "midi":
            if dy:
                p.step(0, dy)
            elif dx:
                p.step(3, dx)
        elif p.mode == "files":
            if dy:
                p.step(p.fb["k"], dy)
        elif p.mode == "save":
            if dx:
                p.step(0, dx)
            elif dy:
                p.step(1, -dy)
