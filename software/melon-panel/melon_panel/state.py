"""The pedal's state (the same messages melon-display gets) -> short messages for the ESP32 screen.

Everything the screen shows is worked out here: texts, bar positions, colours. The screen program only draws,
so most changes to the pedal need no new program on the ESP32. Value texts and themes come from melon-display,
so both screens always say the same.
"""
import time

from melon_display import themes, ui

TOKENS = ("GROUND", "SURFACE", "LINE", "RULE", "IDLE", "CREAM", "SAGE", "LIME", "OK", "AMBER", "BYPASS", "ON_BYPASS")
CLIP_SECONDS = 1.5
RESULT_SECONDS = 4.0
DIM = 15                    # backlight % while the small screen shows its screen saver

# characters that are not in the screen's fonts (tools/prepare.sh)
PLAIN = str.maketrans({"▶": ">", "▸": ">", "◂": "<", "✓": "", "♯": "#", "♭": "b", "→": ">", "Ω": "ohm", "μ": "µ",
                       "\n": " ", "\t": " "})


def clean(s, limit=60):
    return str(s if s is not None else "").translate(PLAIN)[:limit]


def theme_message(key):
    t = themes.tokens(key)
    return {"t": "theme", **{k: t[k].lstrip("#") for k in TOKENS}}


def knob(p):
    """Value part of a parameter: text, unit and the bar."""
    text, unit = ui.fmt(p)
    out = {"text": clean(text, 40), "unit": clean(unit, 10)}
    if p.get("kind") == "enum" and len(p.get("options") or []) > 1:
        n = len(p["options"])
        out.update(n=n, i=max(0, min(n - 1, int(round(float(p.get("value", 0)))))))
    else:
        out["f"] = round(ui.frac(p), 3)
    return out


class State:
    """Collects the messages; pending() gives what the screen doesn't show yet, full() gives everything."""

    def __init__(self, flip=False, light=100, clock=time.monotonic, wall=time.time):
        self.st = {"screen": "boot"}
        self.flip, self.light = flip, light
        self.saver = None
        self.external = self.game = False
        self.clip_until = self.result_until = 0.0
        self.pops = set()               # knobs that moved since the last message: highlighted
        self.sent = {}                  # what the screen has: {"body": msg, "head": msg, ...}
        self.clock, self.wall = clock, wall

    # ---- from melon-pedald
    def apply(self, m):
        op = m.get("op", "update")
        if op == "update":
            m = {k: v for k, v in m.items() if k != "op"}
            if "screen" in m:
                self.external = self.game = False
            self.st.update(m)
        elif op == "param":
            i, params = int(m.get("index", 0)), self.st.get("params") or []
            if 0 <= i < len(params) and params[i] is not None:
                params[i]["value"] = m.get("value", params[i].get("value"))
                params[i]["text"] = m.get("text")
                if m.get("popup", True):
                    self.pops.add(i)
        elif op == "external":
            self.external = bool(m.get("on"))
        elif op == "game":
            if m.get("cmd") in ("start", "stop"):
                self.game = m["cmd"] == "start"
        elif op == "saver":
            self.saver = m.get("state")
        elif op == "clip":
            self.st["clip"] = "IN" if m.get("where") == "in" else "OUT"
            self.clip_until = self.clock() + CLIP_SECONDS
        elif op == "meter":
            self.st["meter"] = m if m.get("on") else None
        elif op == "meter_result":
            self.st["meter_result"] = m
            self.result_until = self.clock() + RESULT_SECONDS
        elif op == "tuner" and m.get("reading") is not None:
            self.st.setdefault("tuner", {})["last"] = m["reading"]

    # ---- to the screen
    def setup(self):
        return {"t": "setup", "flip": self.flip, "light": {None: self.light, "off": 0}.get(self.saver,
                                                                                         min(DIM, self.light))}

    def body(self):
        st = self.st
        if self.external or self.game:
            return {"t": "card", "title": "Games", "right": "", "text": "Game running", "sub": "on the small screen"}
        scr = st.get("screen", "play")
        if scr == "list":
            return self._list(st.get("list") or {})
        if scr == "save":
            s = st.get("save") or {}
            tiles = s.get("tiles") or []
            where = tiles[2].get("value", "") if len(tiles) > 2 else ""
            return {"t": "card", "title": "Save", "right": clean(s.get("plugin"), 30),
                    "text": clean(s.get("name")).strip() or "…", "sub": clean(where)}
        if scr == "tuner":
            return {"t": "card", "title": "Tuner", "right": clean((st.get("tuner") or {}).get("tuning"), 30),
                    "text": "Tuner", "sub": "on the small screen"}
        if scr != "play":
            return {"t": "card", "title": "", "right": "", "text": "Melon Pedal", "sub": "Starting"}
        return self._play()

    def _list(self, lst):
        rows, i = lst.get("rows") or [], int(lst.get("selected", 0) or 0)
        r = rows[i] if 0 <= i < len(rows) else {}
        sub = " · ".join(x for x in (clean(r.get("n"), 8), clean(r.get("meta"), 40)) if x.strip())
        return {"t": "card", "title": clean(lst.get("title"), 40), "right": clean(lst.get("right"), 30),
                "text": clean(r.get("name")), "sub": sub}

    def _play(self):
        st = self.st
        pr, bypass = st.get("preset") or {}, bool(st.get("bypass"))
        pages = int(st.get("pages", 1) or 1)
        if bypass:
            sub = st.get("bypass_note", "Dry signal · effect bypassed")
        else:
            sub = st.get("plugin", "")
            if pages > 1:
                sub = f"{sub} · page {st.get('page', 1)}/{pages}"
        knobs = []
        for p in ((st.get("params") or []) + [None] * 4)[:4]:
            knobs.append(None if p is None else {"label": clean(p.get("label"), 30).upper(), **knob(p)})
        return {"t": "play", "num": clean(pr.get("number"), 3), "name": clean(pr.get("name")),
                "sub": clean(sub, 90), "edited": bool(pr.get("edited")), "bypass": bypass, "knobs": knobs}

    def head(self):
        """The line on top: bank, scene, page dots or REC / LOOP time, MIDI, temperature, DSP load."""
        st, now = self.st, self.clock()
        mid, play = None, st.get("play")
        if st.get("clip") and now < self.clip_until:
            mid = [f"CLIP {st['clip']}", "BYPASS"]
        elif st.get("meter_result") and now < self.result_until:
            r = st["meter_result"]
            mid = [clean(r.get("text"), 20), "OK" if r.get("ok") else "AMBER"]
        elif st.get("meter"):
            db = lambda v: "--" if v is None else ui.num(float(v), 0)
            mid = [f"IN {db(st['meter'].get('in'))}  OUT {db(st['meter'].get('out'))} dB", "SAGE"]
        elif st.get("rec_since"):
            s = max(0, int(self.wall() - st["rec_since"]))
            mid = [f"REC {s // 60}:{s % 60:02d}", "BYPASS"]
        elif play:
            s = max(0.0, self.wall() - float(play.get("since") or self.wall()))
            loop = play.get("mode") == "loop"
            if play.get("secs"):
                s = s % play["secs"] if loop else min(s, play["secs"])
            mid = [f"{'LOOP' if loop else 'PLAY'} {int(s) // 60}:{int(s) % 60:02d}", "OK"]
        right = []
        if st.get("midi") is not None:
            right += [["•", "OK" if st["midi"] else "IDLE"], ["MIDI", "SAGE"]]
        if st.get("pad"):
            right.append(["PAD", "SAGE"])
        if st.get("temp") is not None:
            t = st["temp"]
            right.append([f"{int(round(t))}°", "BYPASS" if t >= 80 else "AMBER" if t >= 70 else "SAGE"])
        if st.get("cpu") is not None:
            c = st["cpu"]
            right.append([f"DSP {int(round(c))}%", "BYPASS" if c >= 85 else "AMBER" if c >= 60 else "SAGE"])
        return {"t": "head", "bank": clean(st.get("bank"), 20), "scene": clean(st.get("scene"), 1), "mid": mid,
                "page": int(st.get("page", 1) or 1), "pages": int(st.get("pages", 1) or 1), "right": right}

    def forget(self):
        """The screen (re)started: pending() sends everything again."""
        self.sent = {}
        self.pops.clear()

    def pending(self):
        """Messages that bring the screen up to date, and take them as sent."""
        out = []
        for key, msg in (("setup", self.setup()), ("theme", theme_message(self.st.get("theme"))),
                         ("head", self.head())):
            if self.sent.get(key) != msg:
                out.append(msg)
                self.sent[key] = msg
        body, old = self.body(), self.sent.get("body")
        if old != body:
            moved = self._only_knobs(old, body)
            if moved is None:
                out.append(body)
            else:
                out += [{"t": "knob", "k": i, **{k: v for k, v in body["knobs"][i].items() if k != "label"},
                         "pop": i in self.pops} for i in moved]
            self.sent["body"] = body
        self.pops.clear()
        return out

    @staticmethod
    def _only_knobs(old, new):
        """Which knobs changed, when nothing else did; None = the whole screen has to go out."""
        if not old or old["t"] != "play" or new["t"] != "play":
            return None
        if {**old, "knobs": 0} != {**new, "knobs": 0}:
            return None
        moved = [i for i in range(4) if old["knobs"][i] != new["knobs"][i]]
        for i in moved:
            a, b = old["knobs"][i], new["knobs"][i]
            if a is None or b is None or a["label"] != b["label"]:
                return None
        return moved
