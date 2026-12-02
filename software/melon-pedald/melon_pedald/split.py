"""Split output: Left = the chain as it is, Right = the chain + Melon Cab.

Optional and off by default. Typical use: the left output goes to a guitar amp (no cab sim needed),
the right output goes to the desk / headphones / a recording, where a cabinet IR is wanted.

  capture -> block 1 -> ... -> block n -+-> Out L   (the left side of the chain, mono)
                                         +-> Melon Cab (split) -> Out R

The cab is its own mod-host instance (chain.SPLIT_INST), never a block of the chain, so presets don't
change it: it is a setting of the pedal's outputs, like the input / output choice. It needs a stereo
output pair (Out 1+2, Out 3+4 ...): with a mono output the setting is kept but the cab is not loaded.
It also stays on while the pedal is bypassed (Right = dry guitar + cab, never a raw DI signal).

Settings (on, the cab's values and its IR file) are kept in ~/.config/melon-pedald/split.json.
"""
import json
import os

SPLIT_PATH = os.path.expanduser("~/.config/melon-pedald/split.json")
CAB_SLUG = "cab"            # Melon Cab (chain._slug of its URI)


class SplitStore:
    def __init__(self, path=SPLIT_PATH):
        self.path = path
        self.on = False
        self.values = {}     # control key -> value (Melon Cab, library controls excluded)
        self.files = {}      # control key -> IR path inside the library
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
            print(f"! could not read the split-output settings ({e})")
            return
        if not isinstance(data, dict):
            return
        self.on = bool(data.get("on", False))
        v, fl = data.get("values"), data.get("files")
        self.values = {str(k): float(x) for k, x in v.items()} if isinstance(v, dict) else {}
        self.files = {str(k): x for k, x in fl.items() if x is None or isinstance(x, str)} if isinstance(fl, dict) else {}

    def save(self):
        if not self.path:
            return
        data = {"on": self.on, "values": self.values, "files": self.files}
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"! could not save the split-output settings ({e})")
