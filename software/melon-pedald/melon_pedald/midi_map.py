"""MIDI map: what a Program Change or Control Change from a MIDI controller does on the pedal.

A Program Change that no rule takes does what the Program Change setting says (app -> Setup:
chain preset / plugin preset / scene / off, hardware.py "pc"), so the map is empty by default.

Set from the Android app (MIDI screen), kept across restarts. Works for every MIDI input at once:
USB controllers and Bluetooth LE MIDI controllers (bt_midi.py), e.g. M-Vave Chocolate / Chocolate Pro.
The NexFoot's knob CCs (A-D turn / press) are not part of the map: they stay the pedal's knobs.

A rule:
  {"type": "pc" | "cc",
   "ch":   0 = any channel, 1-16,
   "num":  CC number 0-127, or program 0-127 (-1 = any program; only with type "pc"),
   "when": "press" | "release" | "any"     (CC only: press = value goes to >= 64, release = value
                                             goes back below 64, any = every message, e.g. a latching
                                             switch that sends 127 / 0 on alternate presses),
   "action": one of ACTIONS,
   "slot": 0-23 for action "preset", 0-3 (= A-D) for action "scene",
   "src":  "" = any controller, or a name that must appear in the MIDI port's name (e.g. "CHOCOLATE")}

Matching: rules for one controller (src) beat rules for any controller, a fixed number beats
"any program"; among equals the first one in the list wins. "press" fires once per press: a CC that
stays at or above 64 (an expression pedal moving in the upper half) does not repeat it.

File: ~/.config/melon-pedald/midi.json
"""
import json
import os

MIDI_PATH = os.path.expanduser("~/.config/melon-pedald/midi.json")

# id -> label shown in the app (order = order in the app's list)
ACTIONS = {
    "preset_next": "Next preset",
    "preset_prev": "Previous preset",
    "preset": "Load preset",
    "scene": "Scene",
    "bypass": "Bypass on / off",
    "bypass_on": "Bypass on",
    "bypass_off": "Effect on",
    "player": "Player play / stop",
    "player_once": "Player: play once",
    "player_loop": "Player: play loop",
    "player_stop": "Player stop",
}
TYPES = ("pc", "cc")
WHENS = ("press", "release", "any")
MAX_RULES = 64


def default_rules():
    """Out of the box: no rules. Program Changes follow the Program Change setting (PC n = preset n+1)."""
    return []


def clean_rule(r):
    """A valid rule from app input, or ValueError."""
    if not isinstance(r, dict):
        raise ValueError("a rule must be an object")
    typ = str(r.get("type", "")).lower()
    if typ not in TYPES:
        raise ValueError("type must be pc or cc")
    ch = int(r.get("ch", 0))
    if not 0 <= ch <= 16:
        raise ValueError("channel must be 0 (any) or 1-16")
    num = int(r.get("num", -1 if typ == "pc" else 0))
    if not (0 <= num <= 127 or (typ == "pc" and num == -1)):
        raise ValueError("number must be 0-127" + (" or -1 (any program)" if typ == "pc" else ""))
    when = str(r.get("when", "press" if typ == "cc" else "any")).lower()
    if when not in WHENS:
        raise ValueError("when must be press, release or any")
    if typ == "pc":
        when = "any"
    action = str(r.get("action", ""))
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    slot = int(r.get("slot", 0) or 0)
    if action == "preset" and not 0 <= slot < 24:
        raise ValueError("slot must be 0-23")
    if action == "scene" and not 0 <= slot < 4:
        raise ValueError("scene must be 0-3 (A-D)")
    src = " ".join(str(r.get("src", "") or "").split())[:64]
    return {"type": typ, "ch": ch, "num": num, "when": when, "action": action,
            "slot": slot if action in ("preset", "scene") else 0, "src": src}


class MidiMap:
    def __init__(self, path=MIDI_PATH):
        self.path = path
        self.rules = default_rules()
        self._high = {}                  # (src, ch, cc) -> last value was >= 64 ("press" edge detection)
        self.load()

    # ------------------------------------------------------------------ file
    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            print(f"! could not read the MIDI map ({e}); using the default")
            return
        rules = data.get("rules") if isinstance(data, dict) else None
        if isinstance(rules, list):
            good = []
            for r in rules[:MAX_RULES]:
                try:
                    good.append(clean_rule(r))
                except (ValueError, TypeError) as e:
                    print(f"! MIDI map: skipped a rule ({e})")
            self.rules = good

    def save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"rules": self.rules}, f, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"! could not save the MIDI map ({e})")

    def set_rules(self, rules):
        """Replace all rules (from the app). Raises ValueError and changes nothing if one is bad."""
        if not isinstance(rules, list):
            raise ValueError("rules must be a list")
        if len(rules) > MAX_RULES:
            raise ValueError(f"at most {MAX_RULES} rules")
        self.rules = [clean_rule(r) for r in rules]
        self._high.clear()
        self.save()

    def reset(self):
        self.rules = default_rules()
        self._high.clear()
        self.save()

    # ----------------------------------------------------------------- match
    def match(self, typ, ch, num, value=0, src=""):
        """The rule a message triggers, or None. typ "pc"/"cc", ch 1-16, num = CC number / program,
        value = CC value, src = the MIDI port's name."""
        if typ == "cc":
            key = (src, ch, num)
            was_high = self._high.get(key, False)
            high = value >= 64
            self._high[key] = high
            edge = {"press": high and not was_high, "release": was_high and not high, "any": True}
        else:
            edge = {"any": True}
        src_l = (src or "").lower()
        best, best_key = None, None
        for n, r in enumerate(self.rules):
            if r["type"] != typ or (r["ch"] and r["ch"] != ch):
                continue
            if r["num"] != -1 and r["num"] != num:
                continue
            if r["src"] and r["src"].lower() not in src_l:
                continue
            if not edge.get(r["when"], False):
                continue
            key = (not r["src"], r["num"] == -1, n)        # specific first, then list order
            if best_key is None or key < best_key:
                best, best_key = r, key
        return best

    def to_list(self):
        return [dict(r) for r in self.rules]


def describe(rule, slot_label=None):
    """Short text for logs: 'CC 20 press -> Next preset'."""
    what = (f"PC {'any' if rule['num'] == -1 else rule['num']}" if rule["type"] == "pc"
            else f"CC {rule['num']} {rule['when']}")
    act = ACTIONS.get(rule["action"], rule["action"])
    if rule["action"] == "preset":
        act += f" {slot_label(rule['slot']) if slot_label else rule['slot'] + 1}"
    elif rule["action"] == "scene":
        act += f" {'ABCD'[rule['slot']]}"
    return f"{what} -> {act}"
