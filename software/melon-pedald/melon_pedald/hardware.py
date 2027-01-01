"""Settings of the pedal's own hardware, made from the Android app (Setup screen) and kept across restarts.

- flip: turn the LCD picture 180° (melon-display rotates each frame). Lets any screen be mounted either way up.
- knobs: for each knob 1-4 (= NexFoot knobs A-D): which physical encoder turns it ("turn", 0-3 = the
  encoders in the order of --gpio-encoders), whether its direction is reversed, and which encoder's push
  switch presses it ("press", 0-3). Fixes wiring mix-ups in software: no soldering.
- pc: what a MIDI Program Change does: "chain" (PC n = chain preset slot n + 1, the default), "plugin"
  (PC n = plugin preset n of the selected block: 0 = Default, 1-10 = factory, 11 on = user presets in list
  order), "scene" (PC 0-3 = scene A-D) or "off".
- midi_ch: the pedal's own MIDI channel, 1-16; 0 = any (the default). Messages on other channels do nothing here.
- midi_out: where MIDI for the other pedals goes: "" = nowhere (the default), "jack" or "usb:<name>"
  (midi_output.py). Both are left alone by "reset".
- trails: a delay or reverb switched off (block off, or by a scene) lets its tail ring (default on).
- fs1 / fs2: what footswitch 1 / 2 do. fs1 "bypass" (press = bypass, the default) or "player" (press = play /
  stop the player's take, player.py); its hold is always the tuner. fs2 "scenes" (press = next scene, hold =
  previous, the default) or "player" (press = play / stop, hold = switch once / loop).
- theme: the screen's colours and boot animation, one per melon of the Melon branding (melon-display
  themes.py). Not touched by "reset" (that is about wiring).
- saver / screen_off: minutes without any input before the LCD shows the screen saver (a slice drifting on
  black) / turns the panel off (0 = never); shift: move the picture by a pixel every few minutes. All three
  keep the LCD from holding a picture (image retention). Not touched by "reset".

File: ~/.config/melon-pedald/hardware.json
"""
import json
import os

HARDWARE_PATH = os.path.expanduser("~/.config/melon-pedald/hardware.json")
KNOBS = 4
PC_MODES = ("chain", "plugin", "scene", "off")
FS1_MODES = ("bypass", "player")
FS2_MODES = ("scenes", "player")
# melon-display/melon_display/themes.py, same order (the app shows them in this order)
THEMES = (("watermelon", "Watermelon"), ("canary-melon", "Canary Melon"), ("honeydew", "Honeydew"),
          ("cantaloupe", "Cantaloupe"), ("santa-claus-melon", "Santa Claus Melon"),
          ("charentais-melon", "Charentais Melon"), ("blood-melon", "Blood Melon"), ("gothic-melon", "Gothic Melon"),
          ("synthwave-melon", "Synthwave Melon"))
THEME_KEYS = tuple(k for k, _ in THEMES)
DEFAULT_THEME = "watermelon"
SAVER_MINUTES = (0, 2, 5, 10, 30)          # 0 = off
SCREEN_OFF_MINUTES = (0, 15, 30, 60)


def default_knobs():
    return [{"turn": k, "press": k, "reverse": False} for k in range(KNOBS)]


class HardwareSettings:
    def __init__(self, path=HARDWARE_PATH):
        self.path = path
        self.flip = False
        self.knobs = default_knobs()
        self.pc = "chain"
        self.midi_ch, self.midi_out = 0, ""
        self.trails = True
        self.theme = DEFAULT_THEME
        self.saver, self.screen_off, self.shift = 5, 30, True
        self.fs1 = "bypass"
        self.fs2 = "scenes"
        self.load()

    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            print(f"! could not read the hardware settings ({e}); using the defaults")
            return
        if not isinstance(data, dict):
            return
        self.flip = bool(data.get("flip", False))
        if data.get("pc") in PC_MODES:
            self.pc = data["pc"]
        try:
            self.set_midi(data.get("midi_ch"), data.get("midi_out"))
        except (TypeError, ValueError):
            pass
        self.trails = bool(data.get("trails", True))
        if data.get("theme") in THEME_KEYS:
            self.theme = data["theme"]
        try:
            self.set_screen(data.get("saver"), data.get("screen_off"), data.get("shift"))
        except ValueError:
            pass
        if data.get("fs1") in FS1_MODES:
            self.fs1 = data["fs1"]
        if data.get("fs2") in FS2_MODES:
            self.fs2 = data["fs2"]
        knobs = data.get("knobs")
        if isinstance(knobs, list):
            for k, m in enumerate(knobs[:KNOBS]):
                if isinstance(m, dict):
                    self.set_knob(k, m.get("turn"), m.get("press"), m.get("reverse"))

    def save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"! could not save the hardware settings ({e})")

    def set_knob(self, k, turn=None, press=None, reverse=None):
        """Change knob k (0-3). Encoder numbers outside 0-3 are refused (ValueError)."""
        if not 0 <= int(k) < KNOBS:
            raise ValueError("knob must be 0-3")
        m = self.knobs[int(k)]
        for key, v in (("turn", turn), ("press", press)):
            if v is not None:
                v = int(v)
                if not 0 <= v < KNOBS:
                    raise ValueError(f"{key} encoder must be 0-3")
                m[key] = v
        if reverse is not None:
            m["reverse"] = bool(reverse)

    def set_pc(self, mode):
        if mode not in PC_MODES:
            raise ValueError(f"pc must be one of {', '.join(PC_MODES)}")
        self.pc = mode

    def set_midi(self, ch=None, out=None):
        """The pedal's MIDI channel (0 = any) and / or its MIDI output (midi_output.py)."""
        if ch is not None and not 0 <= int(ch) <= 16:
            raise ValueError("the MIDI channel must be 0 (any) or 1-16")
        if out is not None:
            out = str(out)
            if out not in ("", "jack") and not (out.startswith("usb:") and 4 < len(out) <= 200):
                raise ValueError("unknown MIDI output")
            self.midi_out = out
        if ch is not None:
            self.midi_ch = int(ch)

    def set_footswitch(self, n, mode):
        """n = 1 or 2."""
        modes = {1: FS1_MODES, 2: FS2_MODES}.get(int(n))
        if modes is None:
            raise ValueError("footswitch must be 1 or 2")
        if mode not in modes:
            raise ValueError(f"footswitch {n} must be one of {', '.join(modes)}")
        setattr(self, f"fs{int(n)}", mode)

    def set_theme(self, key):
        if key not in THEME_KEYS:
            raise ValueError(f"theme must be one of {', '.join(THEME_KEYS)}")
        self.theme = key

    def set_screen(self, saver=None, screen_off=None, shift=None):
        """Screen protection: minutes to the saver / panel off (choices above, 0 = never), pixel shift."""
        if saver is not None:
            if int(saver) not in SAVER_MINUTES:
                raise ValueError(f"saver must be one of {SAVER_MINUTES} minutes")
            self.saver = int(saver)
        if screen_off is not None:
            if int(screen_off) not in SCREEN_OFF_MINUTES:
                raise ValueError(f"screen_off must be one of {SCREEN_OFF_MINUTES} minutes")
            self.screen_off = int(screen_off)
        if shift is not None:
            self.shift = bool(shift)

    def reset(self):
        self.flip = False
        self.knobs = default_knobs()
        self.pc = "chain"
        self.trails = True
        self.fs1, self.fs2 = "bypass", "scenes"

    def to_dict(self):
        return {"flip": self.flip, "knobs": [dict(m) for m in self.knobs], "pc": self.pc, "trails": self.trails,
                "theme": self.theme, "saver": self.saver, "screen_off": self.screen_off, "shift": self.shift,
                "fs1": self.fs1, "fs2": self.fs2, "midi_ch": self.midi_ch, "midi_out": self.midi_out}
