"""melon-display: draws the pedal GUI on the ST7789 from state sent by the controller.

    python3 -m melon_display                 # service: listen on UDP 127.0.0.1:5600
    python3 -m melon_display --test          # colour bars + TOP arrow (set rotation/invert/bgr)
    python3 -m melon_display --demo          # fake knob moves, no controller needed
    python3 -m melon_display --png out/      # render sample screens to PNG files (no hardware)
    python3 -m melon_display --fb /dev/fb0   # monitor instead of the LCD (Melon StudioFX on a PC)
    python3 -m melon_display --png out/ --theme gothic-melon     # sample screens in another melon theme

Melon Breakout (breakout.py) runs here too: op "game" from melon-pedald (start / stop / turn / press).
"""
import argparse
import copy
import json
import math
import os
import socket
import sys
import time

from PIL import Image

from . import breakout, external, kaboom, saver, snake, tempest, themes, ui

ROTATE_180 = getattr(Image, "Transpose", Image).ROTATE_180

POPUP_SECONDS = 1.0
CLIP_SECONDS = 1.5
METER_RESULT_SECONDS = 4.0
MIN_FRAME = 1 / 30
# "screen mounted the other way up" (app: Setup): remembered here so the boot screen is already the right way up,
# before the controller runs; the controller's own setting is read when this file doesn't exist yet
FLIP_PATH = os.path.expanduser("~/.config/melon-display/flip")
PEDALD_HARDWARE = os.path.expanduser("~/.config/melon-pedald/hardware.json")
# colour theme (app: Setup > Theme), remembered here too so the boot animation is already in the right melon
THEME_PATH = os.path.expanduser("~/.config/melon-display/theme")
# the pedal's games (op "game" start with "game": one of these; missing = breakout)
GAMES = {"breakout": breakout.Game, "tempest": tempest.Game, "kaboom": kaboom.Game, "snake": snake.Game}
BOOT_DIR = os.path.join(os.path.dirname(__file__), "boot")


def saved_flip():
    try:
        with open(FLIP_PATH) as f:
            return f.read().strip() == "1"
    except OSError:
        pass
    try:
        with open(PEDALD_HARDWARE) as f:
            return bool(json.load(f).get("flip", False))
    except (OSError, ValueError, AttributeError):
        return False


def save_flip(on):
    try:
        os.makedirs(os.path.dirname(FLIP_PATH), exist_ok=True)
        with open(FLIP_PATH, "w") as f:
            f.write("1" if on else "0")
    except OSError as e:
        print(f"! could not remember the screen orientation ({e})")

def saved_theme():
    try:
        with open(THEME_PATH) as f:
            key = f.read().strip()
            if key in themes.PALETTES:
                return key
    except OSError:
        pass
    try:
        with open(PEDALD_HARDWARE) as f:
            key = json.load(f).get("theme")
            if key in themes.PALETTES:
                return key
    except (OSError, ValueError, AttributeError):
        pass
    return themes.DEFAULT


def save_theme(key):
    try:
        os.makedirs(os.path.dirname(THEME_PATH), exist_ok=True)
        with open(THEME_PATH, "w") as f:
            f.write(key)
    except OSError as e:
        print(f"! could not remember the theme ({e})")


class BootAnimation:
    """The melon boot animation (boot/<theme>.png: a sheet of 320x240 frames, timing in boot/boot.json).

    Plays the intro once, then loops until the controller's first state arrives."""

    def __init__(self, folder=BOOT_DIR):
        self.folder = folder
        self.key, self.frames = None, []
        try:
            with open(os.path.join(folder, "boot.json")) as f:
                self.spec = json.load(f)
        except (OSError, ValueError) as e:
            print(f"! no boot animation ({e})", flush=True)
            self.spec = None
        self.fps = float((self.spec or {}).get("fps", 20))
        self.intro = (self.spec or {}).get("intro", [0, 0])
        self.loop = (self.spec or {}).get("loop", [0, 0])

    def load(self, key):
        """Frames for melon `key` (falls back to Watermelon); False if there are none."""
        if self.spec is None:
            return False
        if key == self.key:
            return bool(self.frames)
        for k in (key, themes.DEFAULT):
            path = os.path.join(self.folder, f"{k}.png")
            try:
                sheet = Image.open(path).convert("RGB")
            except OSError:
                continue
            w, h, cols = self.spec["width"], self.spec["height"], self.spec["cols"]
            self.frames = [sheet.crop(((i % cols) * w, (i // cols) * h, (i % cols + 1) * w, (i // cols + 1) * h))
                           for i in range(self.spec["count"])]
            self.key = key
            return True
        print(f"! no boot animation for {key}", flush=True)
        self.key, self.frames = key, []
        return False

    def index(self, t):
        """Frame number at t seconds from the start: the intro once, then the loop over and over."""
        n = int(t * self.fps)
        a, b = self.intro
        if n <= b - a:
            return a + n
        la, lb = self.loop
        return la + (n - (b - a + 1)) % (lb - la + 1)

    def intro_seconds(self):
        return (self.intro[1] - self.intro[0] + 1) / self.fps

    def loop_seconds(self):
        return (self.loop[1] - self.loop[0] + 1) / self.fps


SAMPLE_DRIVE = {
    "screen": "play", "bank": "BANK 1", "page": 1, "pages": 2, "cpu": 18, "temp": 74, "midi": True,
    "preset": {"number": "03", "name": "Crunch Lead", "edited": True},
    "plugin": "Melon Drive",
    "params": [
        {"label": "Drive", "value": 62, "min": 0, "max": 100, "unit": "%", "default": 50},
        {"label": "Tone", "value": 4800, "min": 200, "max": 10000, "unit": "Hz", "log": True, "default": 2000},
        {"label": "Level", "value": -3, "min": -24, "max": 12, "unit": "dB", "default": 0},
        {"label": "Mode", "value": 1, "kind": "enum", "options": ["Sym", "Asym", "Fuzz"]},
    ],
}
EQ_GAINS = [0, 1, 2, 2.5, 3, 3, 2.5, 2, 4.5, 3, -1.5, -3, -4, -4.5, -4, -3, -2, -1, 0, 1, 2, 3,
            3.5, 4, 4, 3.5, 3, 2, 1, 0, -1]
EQ_FREQS = ["20", "25", "31.5", "40", "50", "63", "80", "100", "125", "160", "200", "250", "315",
            "400", "500", "630", "800", "1k", "1.25k", "1.6k", "2k", "2.5k", "3.15k", "4k", "5k",
            "6.3k", "8k", "10k", "12.5k", "16k", "20k"]
SAMPLE_EQ = {
    "screen": "play", "bank": "BANK 1", "page": 3, "pages": 8, "cpu": 21,
    "preset": {"number": "01", "name": "Clean Sparkle"},
    "plugin": "Melon GraphicEQ", "graph_note": "GraphicEQ · bands 9–12",
    "graph": {"values": EQ_GAINS, "min": -12, "max": 12, "highlight": [8, 11],
              "labels": [[0, "20"], [7, "100"], [17, "1k"], [27, "10k"]]},
    "params": [{"label": f"{EQ_FREQS[b]} Hz", "value": EQ_GAINS[b], "min": -12, "max": 12,
                "unit": "dB", "default": 0, "band": b} for b in range(8, 12)],
}
SAMPLE_CHAIN = dict(SAMPLE_DRIVE, plugin="3/7 · Melon Dirt", chain=[
    {"tag": "GATE", "on": True}, {"tag": "COMP", "on": False}, {"tag": "DRIVE", "on": True, "sel": True},
    {"tag": "AMP", "on": True}, {"tag": "CAB", "on": True}, {"tag": "MOD", "on": False},
    {"tag": "DLY", "on": True}])
TUNER_BASE = {
    "screen": "tuner", "bank": "PLUGIN 16/16", "page": 1, "pages": 3, "midi": True,
    "preset": {"number": "--", "name": "Melon Tuner"}, "plugin": "Melon Tuner",
    "tuner": {"tuning": "Chromatic", "strings": [], "reference": 440.0, "mute": False, "reading": None},
}
TUNER_READING = {"note": "A", "acc": "", "octave": 2, "cents": -12.4, "hz": 109.2, "string": None,
                 "hint": "", "in_tune": False}
BOOT = {"screen": "boot", "boot": {"steps": [["Display", "ok"], ["Waiting for controller", "wait"]]}}


class Screen:
    def __init__(self, lcd, boot_animation=True):
        self.lcd = lcd
        self.st = copy.deepcopy(BOOT)
        self.flip_saved = saved_flip()
        self.st["flip"] = self.flip_saved
        self.theme_saved = ui.apply_theme(saved_theme())
        self.st["theme"] = self.theme_saved
        self.anim = BootAnimation() if boot_animation else None
        if self.anim is not None:
            self.anim.load(self.theme_saved)  # decode the frames before the clock starts
        self.anim_t0 = time.monotonic()     # the boot animation runs from here
        self.anim_until = None              # preview over any screen (op "boot_anim") until then
        self.anim_frame = -1                # frame last drawn
        self.popup, self.popup_until, self.fine = None, 0.0, False
        self.dirty, self.last = True, 0.0
        self.tuner_idle_since = None        # time the last tuner note ended
        self.rec_sec = None                 # REC timer second last drawn
        self.clip_until = 0.0               # "CLIP" in the header until then
        self.result_until = 0.0             # level check verdict ("IN OK") in the header until then
        self.game = None                    # the game on screen (op "game": breakout.py, tempest.py, ...)
        self.pad = (0.0, 0.0)               # game controller D-pad / left stick while a game runs (-1..1)
        self.pad_acc = 0.0
        self.saver_state = None             # screen protection from melon-pedald: None, "saver", "off" (saver.py)
        self.saver = saver.Saver()
        self.shift_step = -1                # pixel shift position last drawn
        self.external = None                # Melon Arcade's frames (op "external", external.py)

    def tuner_idle(self):
        return None if self.tuner_idle_since is None else time.monotonic() - self.tuner_idle_since

    # ---- state
    def apply(self, m):
        op = m.get("op", "update")
        if op == "update":
            m = {k: v for k, v in m.items() if k != "op"}
            if "screen" in m:                # any screen from the controller ends the game (and the arcade)
                self.game = None
                self.end_external()
            if "params" in m and "screen" not in m and self.st.get("screen") == "boot":
                m["screen"] = "play"
            self.st.update(m)
            if "flip" in m and bool(m["flip"]) != self.flip_saved:   # changed in the app: right way up at the next boot
                self.flip_saved = bool(m["flip"])
                save_flip(self.flip_saved)
            if "theme" in m:                                        # app: Setup > Theme (unknown = Watermelon)
                key = ui.apply_theme(str(m["theme"] or ""))
                self.st["theme"] = key
                if key != self.theme_saved:
                    self.theme_saved = key
                    save_theme(key)
        elif op == "param":
            i, params = int(m.get("index", 0)), self.st.get("params") or []
            if 0 <= i < len(params) and params[i] is not None:
                p = params[i]
                p["value"] = m.get("value", p.get("value"))
                p["text"] = m.get("text")
                g = self.st.get("graph")
                if g and p.get("band") is not None and 0 <= p["band"] < len(g.get("values", [])):
                    g["values"][p["band"]] = p["value"]
                if m.get("popup", True):
                    self.popup, self.popup_until = i, time.monotonic() + POPUP_SECONDS
        elif op == "game":                 # Melon Breakout: start / stop, and the knobs while it runs
            cmd = m.get("cmd")
            if cmd == "start":
                self.game = GAMES.get(str(m.get("game") or "breakout"), breakout.Game)()
                self.pad, self.pad_acc = (0.0, 0.0), 0.0
            elif cmd == "pad":                # game controller: held direction (moved on every frame)
                self.pad = (float(m.get("x", 0) or 0), float(m.get("y", 0) or 0))
                if self.game is not None and hasattr(self.game, "pad"):
                    self.game.pad(*self.pad)
            elif cmd == "stop":
                self.game = None
            elif self.game is not None and cmd == "turn":
                self.game.turn(d=m.get("d"), abs=m.get("abs"))
            elif self.game is not None and cmd == "press":
                # controller A: start / launch, but no pause while playing (except Tempest's zapper)
                if not (m.get("btn") == "a" and getattr(self.game, "state", "") == "play"
                        and not getattr(self.game, "A_IN_PLAY", False)):
                    self.game.press(int(m.get("k", 3)))
        elif op == "external":             # Melon Arcade: show its shared-memory frames as they come
            self.end_external()
            if m.get("on"):
                try:
                    self.external = external.External(str(m.get("path") or "/dev/shm/melon-arcade.fb"))
                except (OSError, ValueError) as e:
                    print(f"melon-display: no external frames ({e})", flush=True)
        elif op == "saver":                # screen protection (melon-pedald decides when)
            state = m.get("state")
            if state not in (None, "saver", "off") or state == self.saver_state:
                return
            if state == "off":
                if hasattr(self.lcd, "sleep"):
                    self.lcd.sleep(True)
                else:
                    self.lcd.show(saver.Image.new("RGB", (ui.W, ui.H), "#000000"))
            elif self.saver_state == "off" and hasattr(self.lcd, "sleep"):
                self.lcd.sleep(False)
            if state == "saver":
                self.saver = saver.Saver()
            self.saver_state = state
        elif op == "fine":
            self.fine = bool(m.get("on"))
        elif op == "boot_anim":             # play the boot animation once over the current screen (theme preview)
            if self.anim is not None and self.anim.load(self.st.get("theme", themes.DEFAULT)):
                self.anim_t0 = time.monotonic()
                self.anim_until = self.anim_t0 + self.anim.intro_seconds() + self.anim.loop_seconds()
                self.anim_frame = -1
        elif op == "clip":                  # input / output clipped (melon-pedald, from melon-mix's peaks)
            self.st["clip"] = "in" if m.get("where") == "in" else "out"
            self.clip_until = time.monotonic() + CLIP_SECONDS
        elif op == "meter":                 # level meter (melon-pedald level_meter.py): input / output peaks
            if m.get("on"):
                self.st["meter"] = {"in": m.get("in"), "out": m.get("out"), "secs": m.get("secs")}
            else:
                self.st.pop("meter", None)
        elif op == "meter_result":          # level check verdict, for a few seconds
            self.st["meter_result"] = {"text": str(m.get("text", "")), "ok": bool(m.get("ok"))}
            self.result_until = time.monotonic() + METER_RESULT_SECONDS
        elif op == "tuner":                 # frequent: reading (or None) / mute
            t = self.st.setdefault("tuner", {})
            if "mute" in m:
                t["mute"] = bool(m["mute"])
            if "reading" in m:
                r = m["reading"]
                if r:
                    t["last"], self.tuner_idle_since = r, None
                elif t.get("reading") is not None:
                    self.tuner_idle_since = time.monotonic()
                t["reading"] = r
            if self.st.get("screen") != "tuner":
                return
        if op == "update" and m.get("screen") == "tuner":
            self.tuner_idle_since = None
            self.st.get("tuner", {}).pop("last", None)
        self.dirty = True

    # ---- drawing
    def animating(self):
        """True while the boot animation is on screen: the boot screen (unless a start-up step failed:
        then the checklist says which), or a preview from the app."""
        if self.anim is None:
            return False
        if self.anim_until is not None:
            if time.monotonic() < self.anim_until:
                return self.anim.load(self.st.get("theme", themes.DEFAULT))
            self.anim_until = None
            self.dirty = True
        if self.st.get("screen", "play") != "boot":
            return False
        steps = (self.st.get("boot") or {}).get("steps", [])
        if any(len(s) > 1 and s[1] == "fail" for s in steps):
            return False
        return self.anim.load(self.st.get("theme", themes.DEFAULT))

    def frame(self):
        scr = self.st.get("screen", "play")
        if self.animating():
            self.anim_frame = self.anim.index(time.monotonic() - self.anim_t0)
            return self.anim.frames[self.anim_frame]
        if self.game is not None:
            return self.game.frame(self.st)
        if scr == "boot":
            return ui.boot(self.st)
        if scr == "test":
            return ui.test_pattern(*self.lcd_settings())
        if scr == "list":
            return ui.list_screen(self.st)
        if scr == "save":
            return ui.save_screen(self.st)
        if scr == "tuner":
            return ui.tuner(self.st, idle=self.tuner_idle())
        pop = self.popup if time.monotonic() < self.popup_until or self.fine else None
        return ui.play(self.st, popup=pop, fine=self.fine)

    def lcd_settings(self):
        a = getattr(self.lcd, "settings", (90, True, False))
        return a

    def end_external(self):
        if self.external is not None:
            self.external.close()
            self.external = None
            self.dirty = True

    def tick(self):
        now = time.monotonic()
        if self.external is not None:                 # Melon Arcade: its frames, as they are
            if now - self.last >= MIN_FRAME:
                data = self.external.poll()
                if data is not None:
                    if self.st.get("flip"):
                        data = external.flipped(data)
                    if hasattr(self.lcd, "show_raw"):
                        self.lcd.show_raw(data)
                    else:
                        self.lcd.show(external.to_image(data))
                    self.last = now
            return
        if self.saver_state == "off":                 # panel off: nothing to draw
            return
        if self.saver_state == "saver":               # drifting slice, a few frames a second
            if now - self.last >= 1 / saver.SAVER_FPS:
                img = self.saver.frame(now)
                self.lcd.show(img.transpose(ROTATE_180) if self.st.get("flip") else img)
                self.last = now
            self.dirty = True                         # the normal screen is drawn again on waking
            return
        step = saver.shift_step(now)
        if step != self.shift_step and self.st.get("shift", True):
            self.shift_step, self.dirty = step, True  # pixel shift: next position
        if self.popup is not None and not self.fine and now >= self.popup_until:
            self.popup = None
            self.dirty = True
        if self.st.get("clip") and now >= self.clip_until:
            self.st.pop("clip", None)
            self.dirty = True
        if self.st.get("meter_result") and now >= self.result_until:
            self.st.pop("meter_result", None)
            self.dirty = True
        since = self.st.get("rec_since") or (self.st.get("play") or {}).get("since")
        if since and self.st.get("screen") in ("play", "tuner"):     # REC / PLAY m:ss in the header: once a second
            sec = int(time.time() - since)
            if sec != self.rec_sec:
                self.rec_sec, self.dirty = sec, True
        if self.game is not None:                     # game: move it and draw every frame
            rate = getattr(self.game, "PAD_RATE", 0)
            dt, self.pad_t = min(0.05, now - getattr(self, "pad_t", now)), now
            if rate and self.pad[0]:                  # controller held left / right: clicks at a steady rate
                self.pad_acc += self.pad[0] * rate * dt
                n = int(self.pad_acc)
                if n:
                    self.pad_acc -= n
                    self.game.turn(d=n)
            else:
                self.pad_acc = 0.0
            self.game.update(now)
            self.dirty = True
        if self.animating() and self.anim.index(now - self.anim_t0) != self.anim_frame:
            self.dirty = True                         # boot animation: next frame (20 fps)
        idle = self.tuner_idle() if self.st.get("screen") == "tuner" else None
        if idle is not None and idle >= 1.5:          # the dimmed last note goes away
            self.tuner_idle_since = None
            self.st.get("tuner", {}).pop("last", None)
            self.dirty = True
        if self.dirty and now - self.last >= MIN_FRAME:
            img = self.frame()
            if (self.st.get("shift", True) and self.game is None and not self.animating()
                    and self.st.get("screen") not in ("boot", "test")):
                img = saver.shifted(img, self.shift_step, ui.GROUND)   # screen protection: ±1 pixel
            if self.st.get("flip"):                   # hardware setting from the app: screen mounted the other way up
                img = img.transpose(ROTATE_180)
            self.lcd.show(img)
            self.dirty, self.last = False, now

    def next_wakeup(self):
        now = time.monotonic()
        t = 0.5
        if self.external is not None:
            return max(0.004, MIN_FRAME - (now - self.last))
        if self.saver_state == "off":
            return t
        if self.saver_state == "saver":
            return saver.Saver.fps_wait(now)
        if self.popup is not None and not self.fine:
            t = min(t, max(0.0, self.popup_until - now))
        if self.dirty or self.game is not None:
            t = min(t, max(0.0, MIN_FRAME - (now - self.last)))
        if self.animating():
            el = now - self.anim_t0
            t = min(t, (int(el * self.anim.fps) + 1) / self.anim.fps - el + 0.001)
        idle = self.tuner_idle()
        if idle is not None:
            t = min(t, max(0.0, 1.5 - idle))
        if self.st.get("clip"):
            t = min(t, max(0.0, self.clip_until - now))
        if self.st.get("meter_result"):
            t = min(t, max(0.0, self.result_until - now))
        since = self.st.get("rec_since") or (self.st.get("play") or {}).get("since")
        if since:
            t = min(t, 1.0 - ((time.time() - since) % 1.0) + 0.01)
        return max(0.005, t)


def serve(screen, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    print(f"melon-display: listening on udp://127.0.0.1:{port}", flush=True)
    while True:
        try:
            screen.tick()
        except Exception as e:                       # a bad state must not kill the service
            print(f"melon-display: draw failed: {e!r}", file=sys.stderr, flush=True)
            screen.dirty, screen.last = False, time.monotonic()
        sock.settimeout(screen.next_wakeup())
        try:
            data, _ = sock.recvfrom(65535)
        except socket.timeout:
            continue
        while data:
            try:
                msg = json.loads(data)
                if not isinstance(msg, dict):
                    raise ValueError("message must be a JSON object")
                screen.apply(msg)
            except Exception as e:
                print(f"melon-display: bad message ({e}): {data[:200]!r}", file=sys.stderr, flush=True)
            sock.settimeout(0)
            try:
                data, _ = sock.recvfrom(65535)       # drain the queue, draw once
            except (BlockingIOError, socket.timeout):
                data = None


def demo(screen):
    """Moves fake knobs so the screen can be checked without a controller."""
    screen.apply({"op": "update", **copy.deepcopy(SAMPLE_DRIVE)})
    t0 = time.monotonic()
    phase = -1
    while True:
        t = time.monotonic() - t0
        ph = int(t // 6) % 4
        if ph != phase:
            phase = ph
            if ph == 2:
                screen.apply({"op": "update", **copy.deepcopy(SAMPLE_EQ)})
            if ph == 0:
                screen.apply({"op": "update", **copy.deepcopy(SAMPLE_DRIVE)})
            screen.apply({"op": "update", "bypass": ph == 3})
        if ph in (0, 2) and int(t * 10) % 3 == 0:
            k = int(t // 1.5) % 4 if ph == 0 else int(t // 1.5) % 4
            p = screen.st["params"][k]
            if p.get("kind") != "enum":
                lo, hi = p["min"], p["max"]
                v = lo + (hi - lo) * (0.5 + 0.45 * math.sin(t * 1.3 + k))
                screen.apply({"op": "param", "index": k, "value": round(v, 1)})
        screen.tick()
        time.sleep(0.03)


class PngSink:
    def __init__(self):
        self.img = None

    def show(self, img):
        self.img = img


def render_pngs(outdir, theme=None):
    os.makedirs(outdir, exist_ok=True)
    ui.apply_theme(theme or themes.DEFAULT)
    anim = BootAnimation()
    if anim.load(ui.THEME):                       # the boot animation's last intro frame (logo at rest)
        anim.frames[anim.intro[1]].save(os.path.join(outdir, "boot-animation.png"))
    cases = {
        "play": (SAMPLE_DRIVE, None, False),
        "bypass": (dict(SAMPLE_DRIVE, bypass=True), None, False),
        "popup": (SAMPLE_DRIVE, 0, False),
        "fine": (dict(SAMPLE_DRIVE, params=[dict(SAMPLE_DRIVE["params"][0], value=62.2)] + SAMPLE_DRIVE["params"][1:]), 0, True),
        "popup-enum": (SAMPLE_DRIVE, 3, False),
        "eq": (SAMPLE_EQ, None, False),
        "chain": (SAMPLE_CHAIN, None, False),
        "chain-bypass": (dict(SAMPLE_CHAIN, bypass=True), None, False),
        "chain-popup": (SAMPLE_CHAIN, 1, False),
        "boot": (BOOT, None, False),
    }
    def tun(reading=None, **kw):
        st = copy.deepcopy(TUNER_BASE)
        st.update({k: v for k, v in kw.items() if k != "tuner"})
        st["tuner"].update(kw.get("tuner", {}), reading=reading)
        return st
    tuner_cases = {
        "tuner-idle": (tun(), None),
        "tuner-flat": (tun(TUNER_READING), None),
        "tuner-intune": (tun(dict(TUNER_READING, cents=0.8, hz=110.1, in_tune=True)), None),
        "tuner-muted-sharp": (tun(dict(TUNER_READING, note="F", acc="#", octave=3, cents=21.0, hz=187.2),
                                  tuner={"mute": True}), None),
        "tuner-bypass": (tun(dict(TUNER_READING, cents=-3.5), bypass=True), None),
        "tuner-strings": (tun(dict(TUNER_READING, note="G", octave=3, cents=-37.0, hz=191.9, string=3),
                              tuner={"tuning": "Guitar Standard", "strings": ["E", "A", "D", "G", "B", "E"]}), None),
        "tuner-tune-up": (tun(dict(TUNER_READING, note="E", octave=2, cents=-180.0, hz=74.4, string=0, hint="Tune up"),
                              tuner={"tuning": "Guitar Drop D", "strings": ["D", "A", "D", "G", "B", "E"]}), None),
        "tuner-fading": (tun(None, tuner={"last": dict(TUNER_READING, cents=1.5, in_tune=True)}), 0.5),
    }
    for name, (st, idle) in tuner_cases.items():
        path = os.path.join(outdir, f"{name}.png")
        ui.tuner(st, idle=idle).save(path)
        print(path)
    for name, (st, pop, fine) in cases.items():
        img = ui.boot(st) if st.get("screen") == "boot" else ui.play(st, popup=pop, fine=fine)
        path = os.path.join(outdir, f"{name}.png")
        img.save(path)
        print(path)
    ui.test_pattern(90, True, False).save(os.path.join(outdir, "test.png"))
    # Melon Breakout: title, in play (a few bricks gone, a slice falling, bypass on), game over
    g = breakout.Game(rng=__import__("random").Random(1))
    g.best = 0
    g.frame({}).save(os.path.join(outdir, "breakout-title.png"))
    g.press()
    for key in [(4, c) for c in range(2, 7)] + [(3, 3), (3, 4), (2, 4)]:
        del g.bricks[key]
    g.bricks[(0, 3)][1] = 1
    g.score, g.lives, g.bx, g.by, g.paddle_x = 120, 2, 190, 150, 170
    g.drops = [[120, 175]]
    g.frame({"bypass": True}).save(os.path.join(outdir, "breakout-play.png"))
    g.score, g.new_best = 1830, True
    g.state = "over"
    g.frame({}).save(os.path.join(outdir, "breakout-over.png"))
    game_pngs(outdir)


def game_pngs(outdir):
    """Title and in-play frames of Tempest, Kaboom and Snake."""
    import random
    rng = random.Random(3)
    for name in ("tempest", "kaboom", "snake"):
        g = GAMES[name](rng=rng)
        g.frame({}).save(os.path.join(outdir, f"{name}-title.png"))
        g.press()
        t = 100.0
        for _ in range(int(30 * (6 if name == "tempest" else 4))):   # play a few seconds
            t += 1 / 30
            if name == "kaboom" and g.bombs:
                g.turn(abs=(min(g.bombs, key=lambda b: -b[1])[0] - 25) / 270)
            if name == "snake" and _ % 9 == 0:
                g.turn(d=1 if (_ // 9) % 4 in (0, 1) else -1)
            if name == "tempest" and _ % 20 == 0:
                g.turn(d=1)
            g.update(t)
            if g.state != "play":
                g.press()
        if name == "snake":                                       # a longer snake for the picture
            g.state, g.dir, g.gold = "play", 0, (20, 4)
            g.body = [(14, 6), (13, 6), (12, 6), (11, 6), (11, 7), (11, 8), (12, 8), (13, 8), (14, 8), (15, 8),
                      (15, 9), (15, 10), (14, 10)]
            g.gold_until = __import__("time").monotonic() + 5
        g.frame({}).save(os.path.join(outdir, f"{name}-play.png"))


def main():
    ap = argparse.ArgumentParser(prog="melon-display", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=5600)
    ap.add_argument("--rotation", type=int, choices=(0, 90, 180, 270), default=90)
    ap.add_argument("--no-invert", action="store_true", help="for panels that show inverted colours")
    ap.add_argument("--bgr", action="store_true", help="for panels that swap red and blue")
    ap.add_argument("--spi-hz", type=int, default=40_000_000)
    ap.add_argument("--dc", type=int, default=25)
    ap.add_argument("--rst", type=int, default=24)
    ap.add_argument("--offset-x", type=int, default=0)
    ap.add_argument("--offset-y", type=int, default=0)
    ap.add_argument("--fb", metavar="DEV", help="draw on a Linux framebuffer (e.g. /dev/fb0) instead of the SPI LCD")
    ap.add_argument("--fb-scale", type=float, default=0, help="zoom on the framebuffer (0 = fit the screen)")
    ap.add_argument("--theme", choices=[k for k, _ in themes.names()],
                    help="colour theme for --png / --demo / --test (normally set from the app and remembered)")
    ap.add_argument("--no-boot-animation", action="store_true", help="show the start-up checklist instead")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--test", action="store_true")
    g.add_argument("--demo", action="store_true")
    g.add_argument("--png", metavar="DIR")
    a = ap.parse_args()

    if a.png:
        render_pngs(a.png, a.theme)
        return

    if a.fb:
        from .fbdev import FrameBuffer
        lcd = FrameBuffer(a.fb, scale=a.fb_scale)
        lcd.settings = (90, True, False)              # test pattern: no panel options on a monitor
    else:
        from .st7789 import ST7789
        lcd = ST7789(dc=a.dc, rst=a.rst, speed_hz=a.spi_hz, rotation=a.rotation,
                     invert=not a.no_invert, bgr=a.bgr, offset_x=a.offset_x, offset_y=a.offset_y)
        lcd.settings = (a.rotation, not a.no_invert, a.bgr)
    screen = Screen(lcd, boot_animation=not a.no_boot_animation)
    if a.theme:
        screen.apply({"op": "update", "theme": a.theme})
    try:
        if a.test:
            screen.apply({"op": "update", "screen": "test"})
            screen.tick()
            print("Test pattern shown. Ctrl+C to quit.")
            while True:
                time.sleep(1)
        elif a.demo:
            demo(screen)
        else:
            serve(screen, a.port)
    except KeyboardInterrupt:
        pass
    finally:
        lcd.close()


if __name__ == "__main__":
    main()
