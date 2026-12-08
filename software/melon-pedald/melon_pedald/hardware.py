"""Settings of the pedal's own hardware, made from the Android app (Setup screen) and kept across restarts.

- flip: turn the LCD picture 180° (melon-display rotates each frame). Lets any screen be mounted either way up.
- knobs: for each knob 1-4 (= NexFoot knobs A-D): which physical encoder turns it ("turn", 0-3 = the
  encoders in the order of --gpio-encoders), whether its direction is reversed, and which encoder's push
  switch presses it ("press", 0-3). Fixes wiring mix-ups in software: no soldering.

File: ~/.config/melon-pedald/hardware.json
"""
import json
import os

HARDWARE_PATH = os.path.expanduser("~/.config/melon-pedald/hardware.json")
KNOBS = 4


def default_knobs():
    return [{"turn": k, "press": k, "reverse": False} for k in range(KNOBS)]


class HardwareSettings:
    def __init__(self, path=HARDWARE_PATH):
        self.path = path
        self.flip = False
        self.knobs = default_knobs()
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

    def reset(self):
        self.flip = False
        self.knobs = default_knobs()

    def to_dict(self):
        return {"flip": self.flip, "knobs": [dict(m) for m in self.knobs]}
