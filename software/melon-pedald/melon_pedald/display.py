"""Sends the pedal state to the melon-display service (software/melon-display).

JSON over UDP to 127.0.0.1:5600, and the same to port 5601 for the ESP32 screen
(software/melon-panel). Never blocks and never raises, so the pedal keeps working
when a display service is stopped or not installed.
"""
import json
import socket
from collections import Counter

from . import hdmi, midi_map, views


class Display:
    def __init__(self, enabled=True, host="127.0.0.1", port=5600, panel_port=5601):
        self.enabled = enabled
        self.addrs = [(host, port), (host, panel_port)]     # melon-display, melon-panel
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        self.bands = []            # GraphicEQ-style plugins: controls drawn as a graph
        self.pedal = None          # set by page(): file names for the Library controls
        self.flip = False          # picture turned 180° (hardware setting, sent with every full update)
        self.theme = "watermelon"  # colour theme + boot animation (hardware setting, sent with every full update)
        self.rec_since = None      # recording: time.time() at the start (LCD header: REC mm:ss)
        self.pad_on = False        # game controller connected (LCD header: PAD)
        self.shift = True          # move the picture a pixel every few minutes (hardware setting)
        self.play = None           # player: {"mode": "once"|"loop", "since": time.time() at the top, "secs"} or None

    def rec(self, since):
        self.rec_since = since
        self._send({"op": "update", "rec_since": since})

    def saver(self, state):
        """Screen protection: None = normal, \"saver\" = drifting slice on black, \"off\" = panel off."""
        self._send({"op": "saver", "state": state})

    def set_shift(self, on):
        self.shift = bool(on)
        self._send({"op": "update", "shift": self.shift})

    def pad(self, on):
        self.pad_on = bool(on)
        self._send({"op": "update", "pad": self.pad_on})
    def player(self, pl):
        """The Melon Player block's state (player.PlayState) for the LCD header (PLAY / LOOP m:ss)."""
        import time
        if pl is not None and pl.playing:
            self.play = {"mode": pl.play_mode, "since": time.time() - pl.position(), "secs": pl.seconds}
        else:
            self.play = None
        self._send({"op": "update", "play": self.play})

    def set_flip(self, on):
        self.flip = bool(on)
        self._send({"op": "update", "flip": self.flip})

    def set_theme(self, key):
        self.theme = key
        self._send({"op": "update", "theme": key})

    def external(self, on, path=None):
        """Melon Arcade: show its shared-memory frames (on) or the pedal's own screens again (off)."""
        self._send({"op": "external", "on": bool(on), "path": path})

    def game(self, cmd, **kw):
        """Melon Breakout on melon-display: start / stop, and the knobs (turn d= clicks or abs= 0..1, press k=)."""
        self._send({"op": "game", "cmd": cmd, **kw})

    def boot_anim(self):
        """Play the boot animation once on the LCD (theme preview from the app)."""
        self._send({"op": "boot_anim"})

    def _send(self, msg):
        if not self.enabled:
            return
        if msg.get("op") == "update":
            msg.setdefault("flip", self.flip)     # melon-display restarted: the next update puts it right
            msg.setdefault("theme", self.theme)
            msg.setdefault("rec_since", self.rec_since)
            msg.setdefault("pad", self.pad_on)
            msg.setdefault("shift", self.shift)
            msg.setdefault("play", self.play)
        data = json.dumps(msg).encode()
        for addr in self.addrs:
            try:
                self.sock.sendto(data, addr)
            except OSError:
                pass

    # ---- what the pedal calls
    def page(self, pedal, popup=False):
        """Full state: after loading a plugin or preset, changing page or bypass."""
        if getattr(pedal, "mode", None) == "game":   # something else (app, MIDI) changed the sound: the play
            pedal.mode = "play"                       # screen comes back, which ends the game on the LCD
        if getattr(pedal, "mode", None) == "midi":   # the same for a MIDI mapping being edited: not saved
            pedal.mode, pedal.midi_edit = "play", None
        arc = getattr(pedal, "arcade", None)
        if arc is not None and arc.running:            # the same for Melon Arcade: it saves and stops
            pedal.stop_arcade(show=False)
        plugin = pedal.plugin
        self.pedal = pedal
        self.tuner_mute = None
        if getattr(pedal, "tuner_visible", False):
            return self._tuner_page(pedal)
        eq = views.bands(plugin, getattr(pedal, "values", {}))
        self.bands = eq if eq is not None else _bands(plugin.controls)
        controls = pedal.page_controls()
        preset = pedal.presets.get(pedal.slot) if pedal.slot is not None else None
        chain = getattr(pedal, "chain", [])
        blk = f"{pedal.cur + 1}/{len(chain)} · " if len(chain) > 1 else ""
        off = " · OFF" if chain and not pedal.block.on else ""
        pp = pedal.pp_label() if chain and hasattr(pedal, "pp_label") else ""
        off += f" · {pp}" if pp else ""            # the block's plugin preset ("Saw Lead *")
        if preset:
            bank = f"BANK {pedal.slot // 6 + 1}"
            band = {"number": f"{pedal.slot % 6 + 1:02d}", "name": preset["name"], "edited": pedal.edited}
            sub = f"{blk}{plugin.name}{off}"
        elif pedal.slot is not None:                 # blank preset on an empty slot
            bank = f"BANK {pedal.slot // 6 + 1}"
            band = {"number": f"{pedal.slot % 6 + 1:02d}", "name": "— new —", "edited": bool(chain)}
            sub = f"{blk}{plugin.name}{off} · hold C to save" if chain else "empty · C/D or app: add a block"
        else:
            bank = f"PLUGIN {pedal.idx + 1}/{len(pedal.plugins)}"
            band = {"number": "--", "name": plugin.name, "edited": False}
            sub = f"{blk}not saved · hold C to save{off}"
        msg = {
            "op": "update", "screen": "play", "midi": getattr(self, "midi_ok", True),
            "bank": bank, "preset": band, "plugin": sub,
            "page": pedal.page + 1, "pages": pedal.pages,
            "bypass": pedal.bypassed,
            "params": [self._param(c, pedal.values[c.key]) if c else None for c in controls],
            "graph": None,
            # multi-FX (for the chain strip, docs/multifx-design.md §4; older melon-display ignores it)
            "chain": [{"tag": b.tag, "name": b.short_name, "on": b.on, "sel": i == pedal.cur}
                      for i, b in enumerate(chain)],
            "dsp": pedal.dsp() if hasattr(pedal, "dsp") else None,
            # scene in use (letter in the header), see scenes.py
            "scene": "ABCD"[pedal.scene] if getattr(pedal, "scene", None) is not None else None,
        }
        if msg["dsp"]:                       # header "CPU nn%": live JACK load, else the prediction
            msg["cpu"] = msg["dsp"].get("load", msg["dsp"]["predicted"])
        if self.bands:
            on = [self.bands.index(c) for c in controls if c in self.bands]
            msg["graph"] = {
                "values": [pedal.values[c.key] for c in self.bands],
                "min": self.bands[0].minimum, "max": self.bands[0].maximum,
                "highlight": [min(on), max(on)] if on else [],
                "labels": [],
            }
            msg["graph_note"] = (f"bands {min(on) + 1}–{max(on) + 1} · page {pedal.page + 1}/{pedal.pages}"
                                 if on else f"page {pedal.page + 1}/{pedal.pages}")
        self._send(msg)

    def value(self, k, control, value):
        """Knob k (0-3) changed `control` to `value`."""
        if getattr(self, "tuner_mute", None) is control:      # tuner screen: knob 1 = Mute
            self._send({"op": "tuner", "mute": value >= 0.5 * (control.minimum + control.maximum)})
            return
        p = self._param(control, value)
        self._send({"op": "param", "index": k, "value": p["value"], "text": p.get("text"), "popup": True})

    def browser(self, pedal):
        from .presets import SLOTS, BANK_SIZE, BANKS
        if pedal.tab == "presets":
            rows = []
            for i in range(SLOTS):
                p = pedal.presets.get(i)
                rows.append({"n": f"{i % BANK_SIZE + 1:02d}",
                             "name": p["name"] if p else "— empty —", "empty": not p,
                             "meta": (p.get("plugin_name", "").replace("Melon ", "") if p else ""),
                             "mark": "▶" if i == pedal.slot else ""})
            lst = {"title": "Presets", "right": f"BANK {pedal.sel // BANK_SIZE + 1} of {BANKS}",
                   "hints": [["1", "move · back"], ["2", "plugin presets"], ["3", "plugins"], ["4", "push: load", True]]}
        elif pedal.tab == "pp":
            entries = pedal.browser_rows()
            cur, _, edited = pedal.pp_state(entries[1:])
            rows = [{"n": "+", "name": "Save as new preset", "meta": ""}]
            for i, e in enumerate(entries[1:]):
                rows.append({"n": "F" if e["factory"] else f"{sum(1 for x in entries[1:i + 1] if not x['factory']) + 1:02d}",
                             "name": e["name"], "meta": "factory" if e["factory"] else "user",
                             "mark": "▶" if i == cur else ""})
            sel = entries[pedal.sel] if 0 <= pedal.sel < len(entries) else None
            hints = [["1", "move · back"], ["2", "plugins"]]
            if sel is not None and not sel["factory"]:
                hints.append(["3", "push: overwrite"])
            hints.append(["4", "push: save" if sel is None else "push: load", True])
            lst = {"title": f"{pedal.plugin.name.replace('Melon ', '')} presets"[:22],
                   "right": f"{len(entries) - 1} presets", "hints": hints}
        elif pedal.tab == "games":
            rows = [{"n": "▶", "name": name, "meta": how.split(" = ")[-1]} for _, name, how in pedal.browser_rows()]
            lst = {"title": "Games", "right": f"{len(rows)} games",
                   "hints": [["1", "move · back"], ["2", "HDMI" if hdmi.installed() else "presets"],
                             ["4", "push: play", True]]}
        elif pedal.tab == "hdmi":
            d = pedal.hdmi
            rows = [{"n": "•", "name": name, "meta": info} for _, name, info in d.rows()]
            hints = [["1", "move · back"], ["2", "presets"]]
            if pedal.sel == 0 and not d.busy:
                hints.append(["4", "push: stop" if d.on else "push: start" if d.monitor else "plug in a monitor",
                              d.on or bool(d.monitor)])
            lst = {"title": "HDMI desktop", "right": d.state(), "hints": hints}
        elif pedal.tab == "audio":
            from . import audio_io
            cur_in, cur_out = pedal.io_current()
            rows = [{"n": "IN" if kind == "in" else "OUT", "name": o["label"],
                     "meta": "stereo" if o["stereo"] else "mono",
                     "mark": "✓" if o["id"] == (cur_in if kind == "in" else cur_out) else ""}
                    for kind, o in pedal.io_rows]
            lst = {"title": "Audio I/O", "right": audio_io.card()[:14],
                   "hints": [["1", "move · back"], ["2", "MIDI"], ["4", "push: use", True]]}
        elif pedal.tab == "midi":
            rules = pedal.midi_map.rules
            rows = [{"n": "+", "name": "New mapping", "meta": ""}]
            rows += [{"n": f"{i + 1:02d}", "name": pedal.midi_text(r), "empty": pedal.midi_map.shadowed(i),
                      "meta": "not used" if pedal.midi_map.shadowed(i) else midi_map.trigger_text(r)}
                     for i, r in enumerate(rules)]
            rows += [{"n": "•", "name": b["text"], "meta": f"{b['src']} {b['trigger']}".strip()}
                     for b in pedal.midi_builtin()]
            fixed = pedal.sel > len(rules)
            lst = {"title": "MIDI map", "right": "built in" if fixed else f"{len(rules)} mapping{'' if len(rules) == 1 else 's'}",
                   "hints": [["1", "move · back"], ["2", "games"]] if fixed else
                            [["1", "move · back"], ["2", "games"],
                             ["4", "push: edit" if pedal.sel else "push: add", True]]}
        else:
            # one family at a time (families.py): knob 2 turns through Melon, Guitarix, TooB, ...
            # inside it by type (fuzz, drive, amp, ...): knob 3 goes from type to type
            from .chain import CATEGORY_LABEL, category
            from .families import FAMILY_LABEL, groups, types
            grp = groups(pedal.plugins)
            gi = next((g for g, (_, s, c) in enumerate(grp) if s <= pedal.sel < s + c), 0)
            fid, start, count = grp[gi] if grp else ("other", 0, 0)
            typ, first, n_typ = next((t for t in types(pedal.plugins, start, count) if t[1] <= pedal.sel < t[1] + t[2]),
                                     ("other", start, 0))
            rows = [{"n": f"{j + 1:02d}", "name": pl.name.replace("Melon ", "") if fid == "melon" else pl.name,
                     "meta": CATEGORY_LABEL.get(category(pl), "FX"),
                     "mark": "✓" if start + j == pedal.idx else ""}
                    for j, pl in enumerate(pedal.plugins[start:start + count])]
            lst = {"title": f"{FAMILY_LABEL.get(fid, 'Other')} · {gi + 1}/{len(grp)}",
                   "right": f"{CATEGORY_LABEL.get(typ, 'FX')} {pedal.sel - first + 1}/{n_typ}",
                   "hints": [["1", "move"], ["2", "family"], ["3", "type · add"], ["4", "replace", True]]}
            lst.update(rows=rows, selected=pedal.sel - start)
            self._send({"op": "update", "screen": "list", "list": lst})
            return
        lst.update(rows=rows, selected=pedal.sel)
        self._send({"op": "update", "screen": "list", "list": lst})

    def midi_rule(self, edit):
        """The MIDI mapping editor (midi_edit.py): one row per line of the rule."""
        rows = [{"n": "", "name": name, "meta": edit.value_text(key)} for key, name in edit.lines()]
        hints = [["1", "line · push: cancel"], ["4", "change · push: save", True]]
        if edit.index is not None:
            hints = [["1", "push: cancel"], ["3", "again: delete" if edit.confirm else "push: delete", edit.confirm],
                     ["4", "push: save", True]]
        self._send({"op": "update", "screen": "list", "list": {
            "title": "New mapping" if edit.index is None else f"Mapping {edit.index + 1}",
            "right": edit.error or ("learned" if edit.learned else "press a MIDI button"), "hints": hints,
            "rows": rows, "selected": edit.row, "big_meta": True}})

    def midi_map(self, pedal):
        """The MIDI map changed. Apps get ev "midi"."""

    def param(self, control, value):
        """A control of the selected block that is not on the LCD now changed. Apps get ev "param"."""

    def files(self, pedal):
        """File browser of Melon NAM / Melon Cab: folders first, then files."""
        from . import library
        fb = pedal.fb
        lib, c = fb["lib"], fb["c"]
        current = pedal.files.get(c.key)
        here = fb["folder"]
        rows = []
        for kind, name in fb["rows"]:
            if kind == "none":
                rows.append({"n": "", "name": "— None —", "empty": True, "mark": "✓" if not current else ""})
            elif kind == "dir":
                inside = f"{here}/{name}/" if here else f"{name}/"
                n = sum(1 for f in lib.files if f.startswith(inside))
                rows.append({"n": "▸", "name": name, "meta": str(n)})
            else:
                rel = f"{here}/{name}" if here else name
                ext = name.rsplit(".", 1)[-1].upper() if "." in name else ""
                rows.append({"n": "", "name": library.title(name), "meta": ext,
                             "mark": "✓" if rel == current else ""})
        title = here.rsplit("/", 1)[-1] if here else f"{library.kind_of(c) or ''} library"
        lst = {"title": title[:22], "right": f"{pedal.sel + 1}/{len(rows)}",
               "hints": [[str(fb["back"] + 1), "push: up" + (" · jump" if fb["jump"] == fb["back"] else "")],
                         [str(fb["jump"] + 1), "jump"] if fb["jump"] != fb["back"] else None,
                         [str(fb["k"] + 1), "turn · push: open", True]],
               "rows": rows, "selected": pedal.sel}
        lst["hints"] = [h for h in lst["hints"] if h]
        self._send({"op": "update", "screen": "list", "list": lst})

    def save(self, pedal, where):
        from .presets import CHARSET
        name, cur = pedal.save_name, pedal.save_cursor
        ch = name[cur]
        i = CHARSET.find(ch) if ch in CHARSET else 0
        wheel = [CHARSET[(i + d) % len(CHARSET)] for d in range(-3, 4)]
        self._send({"op": "update", "screen": "save", "save": {
            "name": "".join(name), "cursor": cur, "wheel": wheel, "plugin": pedal.plugin.name,
            "tiles": [
                {"label": "cursor · push: cancel", "value": f"◂ {cur + 1}/{len(name)} ▸"},
                {"label": "turn: character", "value": "space" if ch == " " else ch},
                {"label": "plugin preset" if getattr(pedal, "save_kind", "chain") == "pp" else "turn: slot",
                 "value": where},
                {"label": "push", "value": "Save", "accent": True},
            ]}})

    def tuner(self, reading):
        """A new tuner reading (tuner.reading() dict, or None = no note). Called ~50 times/s."""
        self._send({"op": "tuner", "reading": reading})

    def _tuner_page(self, pedal):
        st = pedal.tuner_state()
        self.tuner_mute = pedal.plugin.control("mute")
        preset = pedal.presets.get(pedal.slot) if pedal.slot is not None else None
        self._send({
            "op": "update", "screen": "tuner", "midi": getattr(self, "midi_ok", True),
            "bank": f"BANK {pedal.slot // 6 + 1}" if preset else f"PLUGIN {pedal.idx + 1}/{len(pedal.plugins)}",
            "preset": {"number": f"{pedal.slot % 6 + 1:02d}" if preset else "--",
                       "name": preset["name"] if preset else pedal.plugin.name, "edited": pedal.edited},
            "plugin": pedal.plugin.name,
            "page": pedal.page + 1, "pages": pedal.pages, "bypass": pedal.bypassed,
            "params": [], "graph": None,
            "tuner": {"tuning": st["tuning"], "strings": st["strings"], "reference": st["reference"],
                      "mute": st["mute"], "reading": None},
        })

    def dsp_load(self, percent):
        """Live DSP load for the header ("DSP nn%"); sent about once a second."""
        self._send({"op": "update", "cpu": round(float(percent))})

    def clip(self, where, counts=None):
        """The input ("in") or output ("out") clipped: "CLIP" in the header for a moment."""
        self._send({"op": "clip", "where": where})

    def meter(self, live):
        """Live input / output peaks (dBFS) for the LCD header during a level check or with the LCD meter on;
        None takes it away (level_meter.py)."""
        if live is None:
            if getattr(self, "_meter_on", False):
                self._meter_on = False
                self._send({"op": "meter", "on": False})
            return
        self._meter_on = True
        self._send({"op": "meter", "on": True, "in": live.get("in_peak"), "out": live.get("out_peak"),
                    "secs": live.get("checking")})

    def meter_result(self, text, ok):
        """The level check's verdict in the LCD header for a few seconds ("IN OK", "IN HOT"...)."""
        self._send({"op": "meter_result", "text": str(text), "ok": bool(ok)})

    def temp(self, celsius):
        """CPU temperature for the header ("61°"); sent when it changes by 1 °C or more."""
        self._send({"op": "update", "temp": round(float(celsius))})

    def audio(self, pedal):
        """Inputs / outputs changed (the list screen is redrawn by browser(); apps get ev "audio")."""

    def split(self, pedal):
        """Split output changed (Left = chain, Right = chain + Melon Cab). Apps get ev "split"; the LCD
        header's DSP number follows with the next page update."""

    def notice(self, text):
        """A short message (e.g. a refused chain change). melon-display may not show it yet."""
        self._send({"op": "notice", "text": str(text)})

    def midi(self, connected):
        self.midi_ok = connected
        self._send({"op": "update", "midi": bool(connected)})

    def bypass(self, on):
        self._send({"op": "update", "bypass": bool(on)})

    def stopped(self):
        self._send({"op": "update", "screen": "boot",
                    "boot": {"steps": [["Display", "ok"], ["Waiting for controller", "wait"]]}})

    # ---- Control -> display parameter
    def _param(self, c, value):
        p = {"label": c.label, "min": c.minimum, "max": c.maximum, "default": c.default}
        if c.choices:
            vals = [v for v, _ in c.choices]
            idx = min(range(len(vals)), key=lambda i: abs(vals[i] - value))
            p.update(kind="enum", options=[lab for _, lab in c.choices], value=idx,
                     default=min(range(len(vals)), key=lambda i: abs(vals[i] - c.default)),
                     min=0, max=len(vals) - 1)
        elif c.toggled:
            mid = (c.minimum + c.maximum) / 2
            p.update(kind="toggle", value=1 if value >= mid else 0, min=0, max=1)
        else:
            p.update(value=value, unit=c.unit, log=c.logarithmic)
            if c.integer:
                p["kind"] = "int"
        if c in self.bands:
            p["band"] = self.bands.index(c)
        text = self.pedal.lib_text(c, value) if self.pedal is not None else None
        if text is not None:                       # Melon NAM / Melon Cab: show the file name
            n = len(self.pedal.lib_of(c).files)
            p.update(kind="file", text=text, unit="", min=-1, max=max(0, n - 1))
        return p


def _bands(controls):
    """Ten or more dB controls with the same range (e.g. Melon GraphicEQ) -> draw them as a graph."""
    db = [c for c in controls if c.unit == "dB" and not c.choices and not c.toggled]
    if len(db) < 10:
        return []
    rng, n = Counter((c.minimum, c.maximum) for c in db).most_common(1)[0]
    return [c for c in db if (c.minimum, c.maximum) == rng] if n >= 10 and rng[0] < 0 < rng[1] else []
