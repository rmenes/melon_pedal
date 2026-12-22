"""MIDI map: what a Program Change or Control Change from a MIDI controller does on the pedal.

A Program Change that no rule takes does what the Program Change setting says (app -> Setup:
chain preset / plugin preset / scene / off, hardware.py "pc"), so the map is empty by default.

Set on the pedal (browser -> MIDI tab, midi_edit.py) or in the apps (MIDI screen), kept across restarts. Works for every MIDI input at once:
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
   "slot": 0-23 for "preset", 0-3 (= A-D) for "scene", 0-3 (= knob 1-4) for "knob",
           0-9 (= position in the chain) for the "block" actions without a "plugin",
   "plugin": plugin URI: the first block of the chain with this plugin ("block" actions, "param", "param_toggle"),
   "param":  control key of that plugin ("param", "param_toggle"),
   "lo", "hi": 0-100 (% of the parameter's travel). "param": CC value 0 -> lo, 127 -> hi (lo > hi = reversed);
           "param_toggle": each press switches between the two,
   "src":  "" = any controller, or a name that must appear in the MIDI port's name (e.g. "CHOCOLATE")}

plugin / param / lo / hi are only in a rule whose action uses them. ACTION_ARGS says which fields an action uses, so an
editor can build its form from it. "param" and "knob" follow a CC's value (FOLLOW): only with type "cc", and
"when" is always "any".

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
    "scene_next": "Next scene",
    "scene_prev": "Previous scene",
    "bypass": "Bypass on / off",
    "bypass_on": "Bypass on",
    "bypass_off": "Effect on",
    "block": "Block on / off",
    "block_on": "Block on",
    "block_off": "Block off",
    "param": "Control a parameter",
    "param_toggle": "Switch a parameter",
    "knob": "Turn a pedal knob",
    "page_next": "Next knob page",
    "block_next": "Select next block",
    "tuner": "Tuner on / off",
    "rec": "Record start / stop",
    "player": "Player play / stop",
    "player_once": "Player: play once",
    "player_loop": "Player: play loop",
    "player_stop": "Player stop",
}
# action -> the rule fields it needs, for the editors: [{"key": rule field, "kind": what to choose from, "label"}]
#   kinds: preset (0-23), scene (0-3), knob (0-3), block ("plugin" URI, or "" and "slot" = position 0-9),
#          plugin (URI), param (control key of "plugin", ask with op midi_params), percent (0-100)
_BLOCK = [{"key": "plugin", "kind": "block", "label": "Block"}]
_PARAM = [{"key": "plugin", "kind": "plugin", "label": "Plugin"}, {"key": "param", "kind": "param", "label": "Parameter"},
          {"key": "lo", "kind": "percent", "label": "From"}, {"key": "hi", "kind": "percent", "label": "To"}]
ACTION_ARGS = {
    "preset": [{"key": "slot", "kind": "preset", "label": "Preset"}],
    "scene": [{"key": "slot", "kind": "scene", "label": "Scene"}],
    "knob": [{"key": "slot", "kind": "knob", "label": "Knob"}],
    "block": _BLOCK, "block_on": _BLOCK, "block_off": _BLOCK,
    "param": _PARAM, "param_toggle": _PARAM,
}
FOLLOW = ("param", "knob")               # follow the CC's value: CC only, every message
SLOTS_OF = {"preset": 24, "scene": 4, "knob": 4, "block": 10}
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
    if action in FOLLOW:
        if typ != "cc":
            raise ValueError(f"{ACTIONS[action]!r} needs a Control Change")
        when = "any"
    kinds = {a["key"]: a["kind"] for a in ACTION_ARGS.get(action, [])}
    extra = {}
    if "plugin" in kinds:
        extra["plugin"] = str(r.get("plugin", "") or "").strip()[:300]
        if kinds["plugin"] == "plugin" and not extra["plugin"]:
            raise ValueError("choose a plugin")
    if "param" in kinds:
        extra["param"] = str(r.get("param", "") or "").strip()[:300]
        if not extra["param"]:
            raise ValueError("choose a parameter")
        for k, default in (("lo", 0), ("hi", 100)):
            v = r.get(k)
            extra[k] = default if v is None else int(v)
            if not 0 <= extra[k] <= 100:
                raise ValueError(f"{k} must be 0-100 (%)")
        if action == "param_toggle" and extra["lo"] == extra["hi"]:
            raise ValueError("the two values are the same")
    slot = int(r.get("slot", 0) or 0)
    kind = kinds.get("slot") or ("block" if kinds.get("plugin") == "block" and not extra["plugin"] else None)
    if kind is None:
        slot = 0
    elif not 0 <= slot < SLOTS_OF[kind]:
        raise ValueError(f"{kind} must be 0-{SLOTS_OF[kind] - 1}")
    src = " ".join(str(r.get("src", "") or "").split())[:64]
    return {"type": typ, "ch": ch, "num": num, "when": when, "action": action,
            "slot": slot, "src": src, **extra}


def action_info():
    """{action id: {"args": [...], "cc_only": bool}} for the editors (ev "midi")."""
    return {a: {"args": ACTION_ARGS.get(a, []), "cc_only": a in FOLLOW} for a in ACTIONS}


class MidiMap:
    def __init__(self, path=MIDI_PATH):
        self.path = path
        self.rules = default_rules()
        self.rev = 0                     # goes up with every change: an editor with an old list is refused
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
        self._changed()

    def _changed(self):
        self.rev += 1
        self._high.clear()
        self.save()

    def _check(self, i, rev):
        if rev is not None and int(rev) != self.rev:
            raise ValueError("the MIDI map was changed somewhere else, try again")
        if i is not None and not 0 <= int(i) < len(self.rules):
            raise ValueError("no such rule")

    def put(self, i, rule, rev=None):
        """Replace rule i, or add one at the end (i None). Returns its index. rev = the map's rev the editor saw."""
        self._check(i, rev)
        rule = clean_rule(rule)
        if i is None:
            if len(self.rules) >= MAX_RULES:
                raise ValueError(f"at most {MAX_RULES} rules")
            self.rules.append(rule)
            i = len(self.rules) - 1
        else:
            self.rules[int(i)] = rule
        self._changed()
        return int(i)

    def delete(self, i, rev=None):
        if i is None:
            raise ValueError("no such rule")
        self._check(i, rev)
        self.rules.pop(int(i))
        self._changed()

    def shadowed(self, i):
        """Rule i never fires: an earlier rule takes the same message."""
        r = self.rules[i]
        return any(e["type"] == r["type"] and e["num"] == r["num"] and e["src"].lower() == r["src"].lower()
                   and e["ch"] in (0, r["ch"]) and e["when"] in ("any", r["when"]) for e in self.rules[:i])

    def reset(self):
        self.rules = default_rules()
        self._changed()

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


def trigger_text(rule):
    """'CC 20 press ch 2' / 'PC any': the message a rule waits for."""
    if rule["type"] == "pc":
        what = f"PC {'any' if rule['num'] == -1 else rule['num']}"
    else:
        what = f"CC {rule['num']}" + ("" if rule["action"] in FOLLOW else
                                      {"any": " every"}.get(rule["when"], f" {rule['when']}"))
    return what + (f" ch {rule['ch']}" if rule["ch"] else "")


def plugin_name(uri):
    """A readable name for a plugin that is not installed: the end of its URI."""
    return uri.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1] or uri


def action_text(rule, slot_label=None, plugin_label=None, param_label=None):
    """'Load preset 1-03', 'Dirt on / off', 'Delay: Mix 0-100%'. The label functions turn a slot / plugin URI /
    (URI, control key) into the names on the pedal."""
    act, label = rule["action"], ACTIONS.get(rule["action"], rule["action"])
    if act == "preset":
        return f"{label} {slot_label(rule['slot']) if slot_label else rule['slot'] + 1}"
    if act == "scene":
        return f"{label} {'ABCD'[rule['slot']]}"
    if act == "knob":
        return f"Knob {rule['slot'] + 1}"
    uri = rule.get("plugin", "")
    name = (plugin_label(uri) if plugin_label else plugin_name(uri)) if uri else ""
    if act in ("block", "block_on", "block_off"):
        return (name or f"Block {rule['slot'] + 1}") + label[len("Block"):]
    if act in ("param", "param_toggle"):
        par = param_label(uri, rule["param"]) if param_label else rule["param"].rsplit(":", 1)[-1]
        rng = f"{rule['lo']}-{rule['hi']}%" if act == "param" else f"{rule['lo']} / {rule['hi']}%"
        return f"{name}: {par} {rng}"
    return label


def describe(rule, slot_label=None):
    """Short text for logs: 'CC 20 press -> Next preset'."""
    return f"{trigger_text(rule)} -> {action_text(rule, slot_label)}"
