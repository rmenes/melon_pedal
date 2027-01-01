"""One rule of the MIDI map being edited on the LCD (browser -> MIDI tab, Pedal.mode "midi").

The rule is a list of lines (message, number, function, ...). Knob 1 turns through the lines, knob 4 changes the line
and saves when pressed, knob 3 pressed twice deletes the rule, knob 1 pressed cancels. While the editor is open, a
button pressed on a MIDI controller fills in the message instead of acting (learn()).

Every line has a list of options, each (the rule fields it sets, text): there is nothing to type.
"""
from . import midi_map
from .presets import SLOTS, label

NEW = {"type": "cc", "ch": 0, "num": 0, "when": "press", "action": "preset_next", "slot": 0, "src": ""}
MAX_BLOCKS = midi_map.SLOTS_OF["block"]


class MidiEdit:
    def __init__(self, pedal, index=None):
        self.p = pedal
        self.index = index                        # None = a new rule
        self.rev = pedal.midi_map.rev             # an app that changes the map meanwhile makes the save fail
        self.rule = {**NEW, **(pedal.midi_map.rules[index] if index is not None else {})}
        self.row = 0
        self.learned = False
        self.error = ""                           # why the last save was refused (the LCD's top right corner)
        self.confirm = False                      # knob 3 was pressed once: again = delete

    @property
    def title(self):
        return "New mapping" if self.index is None else f"Mapping {self.index + 1}"

    @property
    def status(self):
        """The LCD's top right corner."""
        return self.error or ("learned" if self.learned else "press a MIDI button")

    # ---------------------------------------------------------------- the lines
    def lines(self):
        """[(id, label)] of the rule as it is now."""
        r = self.rule
        out = [("type", "Message"), ("num", "Number"), ("action", "Function")]
        out += [(a["key"], a["label"]) for a in midi_map.ACTION_ARGS.get(r["action"], [])]
        if r["type"] == "cc" and r["action"] not in midi_map.FOLLOW:
            out.append(("when", "When"))
        return out + [("ch", "Channel"), ("src", "Controller")]

    def options(self, key):
        """[(fields, text)] to choose from on line `key`."""
        p, r = self.p, self.rule
        if key == "type":
            return [({"type": "cc"}, "Control Change"), ({"type": "pc"}, "Program Change")]
        if key == "num":
            return [({"num": n}, "any" if n < 0 else str(n)) for n in range(-1 if r["type"] == "pc" else 0, 128)]
        if key == "action":
            return [({"action": a}, text) for a, text in midi_map.ACTIONS.items()
                    if r["type"] == "cc" or a not in midi_map.FOLLOW]
        if key == "when":
            return [({"when": "press"}, "press"), ({"when": "release"}, "release"), ({"when": "any"}, "every message")]
        if key == "ch":
            return [({"ch": n}, str(n) if n else "any") for n in range(17)]
        if key == "src":
            names = [n for n in p.midi_ports.values()] + [r["src"]]
            return [({"src": n}, n or "any") for n in dict.fromkeys([""] + names)]
        if key == "slot":
            if r["action"] == "preset":
                return [({"slot": i}, f"{label(i)} {(p.presets.get(i) or {}).get('name', '(empty)')}")
                        for i in range(SLOTS)]
            return [({"slot": i}, "ABCD"[i] if r["action"] == "scene" else str(i + 1)) for i in range(4)]
        if key == "plugin":
            uris = list(dict.fromkeys([b.plugin.uri for b in p.chain] + ([r["plugin"]] if r.get("plugin") else [])))
            by_plugin = [({"plugin": u, "slot": 0}, self._plugin_text(u)) for u in uris]
            if r["action"] in ("param", "param_toggle"):
                return [o for o in by_plugin if self._params(o[0]["plugin"])]
            return by_plugin + [({"plugin": "", "slot": i}, f"block {i + 1}" + (
                f" ({p.chain[i].short_name})" if i < len(p.chain) else "")) for i in range(MAX_BLOCKS)]
        if key == "param":
            opts = [({"param": c.key}, c.label) for c in self._params(r.get("plugin", ""))]
            if r.get("param") and not any(o[0]["param"] == r["param"] for o in opts):   # plugin not installed
                opts.append(({"param": r["param"]}, r["param"].rsplit(":", 1)[-1]))
            return opts
        vals = sorted(set(range(0, 101, 5)) | {r[key]})                # lo / hi
        return [({key: v}, f"{v}%") for v in vals]

    def _plugin_text(self, uri):
        pl = self.p.plugin_by_uri(uri)
        return pl.name.replace("Melon ", "") if pl else midi_map.plugin_name(uri)

    def _params(self, uri):
        pl = self.p.plugin_by_uri(uri)
        return self.p.midi_params(pl) if pl else []

    def current(self, key, opts=None):
        """Index of the rule's value in options(key), or -1."""
        opts = self.options(key) if opts is None else opts
        return next((i for i, (f, _) in enumerate(opts) if all(self.rule.get(k) == v for k, v in f.items())), -1)

    def value_text(self, key):
        opts = self.options(key)
        i = self.current(key, opts)
        return opts[i][1] if i >= 0 else "-"

    def _put(self, fields):
        """Set fields, then make the lines that depend on them valid."""
        r = self.rule
        old = dict(r)
        self.error = ""
        r.update(fields)
        if r["type"] == "cc" and r["num"] < 0:
            r["num"] = 0
        if r["type"] == "pc" and r["action"] in midi_map.FOLLOW:
            r["action"] = "preset_next"
        if (old["action"] in midi_map.FOLLOW and r["action"] not in midi_map.FOLLOW) or old["type"] != r["type"]:
            r["when"] = "press"                    # a parameter follows every message, a button acts once
        if r["action"] != old["action"]:
            r["slot"] = 0
            r.setdefault("plugin", "")
            r.setdefault("lo", 0)
            r.setdefault("hi", 100)
        args = {a["key"] for a in midi_map.ACTION_ARGS.get(r["action"], [])}
        for key in ("plugin", "param"):            # the plugin changed: its first parameter
            if key in args and self.current(key) < 0:
                opts = self.options(key)
                r.update(opts[0][0] if opts else {key: ""})

    # ---------------------------------------------------------------- knobs
    def step(self, k, delta, accel=1):
        """An encoder click (relative)."""
        if k == 0:
            self._go(self.row + delta)
        elif k == 3:
            key = self.lines()[self.row][0]
            opts = self.options(key)
            self._choose(opts, self.current(key, opts) + delta * (accel if key == "num" else 1))

    def turn(self, k, n):
        """A knob with a position (NexFoot), n = 0..1."""
        if k == 0:
            self._go(int(n * len(self.lines())))
        elif k == 3:
            opts = self.options(self.lines()[self.row][0])
            self._choose(opts, int(n * len(opts)))

    def _go(self, row):
        row = max(0, min(len(self.lines()) - 1, row))
        if row != self.row:
            self.row, self.confirm = row, False
            self.show()

    def _choose(self, opts, i):
        if not opts:
            return
        fields = opts[max(0, min(len(opts) - 1, i))][0]
        if any(self.rule.get(k) != v for k, v in fields.items()):
            self.confirm = False
            self._put(fields)
            self.show()

    def press(self, k):
        p = self.p
        if k == 0:
            print("  mapping: cancelled")
            p.close_midi_edit()
        elif k == 2 and self.index is not None:
            if not self.confirm:
                self.confirm = True
                return self.show()
            self._store(lambda: p.midi_map.delete(self.index, self.rev), "deleted", self.index)
        elif k == 3:
            self._store(lambda: p.midi_map.put(self.index, self.rule, self.rev), "saved")

    def _store(self, change, what, row=None):
        p = self.p
        try:
            i = change()
        except ValueError as e:
            print(f"! mapping: {e}")
            if self.rev != p.midi_map.rev:         # changed in an app: this editor's index means nothing now
                return p.close_midi_edit(0)
            self.error = str(e)
            return self.show()
        print(f"  mapping {what}: {midi_map.trigger_text(self.rule)} -> {p.midi_text(self.rule)}")
        p.close_midi_edit(i + 1 if row is None else row)
        p.midi_map_changed()

    # ---------------------------------------------------------------- learn
    def learn(self, event):
        """A message from a controller: this rule waits for it from now on."""
        r = self.rule
        if event["type"] == "cc" and event["value"] < 64 and self.learned and r["num"] != event["num"]:
            return                                 # the release of another button
        self.learned = True
        if (r["type"], r["num"]) != (event["type"], event["num"]):
            self.confirm = False
            self._put({"type": event["type"], "num": event["num"]})
            if r["ch"]:
                r["ch"] = event["ch"]
            if r["src"]:
                r["src"] = event["src"]
            self.show()

    def show(self):
        self.row = min(self.row, len(self.lines()) - 1)
        key, name = self.lines()[self.row]
        print(f"  > {name}: {self.value_text(key)}" + ("   press C again = delete" if self.confirm else ""))
        self.p.display.midi_rule(self)


class MidiSettings(MidiEdit):
    """The pedal's MIDI channel and MIDI OUT, edited with the same knobs: knob 4 turned = change, pressed = save."""
    title = "Channel & MIDI OUT"

    def __init__(self, pedal):
        super().__init__(pedal)
        self.rule = {"ch": pedal.hw.midi_ch, "out": pedal.hw.midi_out}

    @property
    def status(self):
        return self.error

    def lines(self):
        return [("ch", "Pedal's channel"), ("out", "MIDI OUT")]

    def options(self, key):
        if key == "ch":
            return [({"ch": n}, str(n) if n else "any") for n in range(17)]
        return [({"out": i}, name) for i, name in self.p.midi_out.options()]

    def _put(self, fields):
        self.rule.update(fields)

    def press(self, k):
        if k == 0:
            self.p.close_midi_edit()
        elif k == 3:
            self.p.set_midi(self.rule["ch"], self.rule["out"])
            self.p.close_midi_edit()

    def learn(self, event):
        """Buttons pressed meanwhile do nothing."""
