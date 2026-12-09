"""Scenes: four named snapshots inside a chain preset (after Ardor, docs/optimization-backlog.md).

A scene holds, for every block of the preset's chain, its control values and whether it is on, plus a level
trim (dB, done by melon-mix's master gain). Recalling a scene never rebuilds the chain: only values change,
at once or moved smoothly over the preset's ramp time (0.1 - 10 s). Files (NAM models, IRs) are not part of
scenes. A delay or reverb that a scene switches off can "let ring" (trails, see Pedal.set_block_on).

Stored in the preset:  "scenes": [scene | null] x 4,  "scene_ramp": seconds (0 = at once)
    scene = {"name": "Lead", "trim": -1.5, "blocks": [{"plugin": uri, "values": {key: value}, "on": true}, ...]}
A scene only applies to blocks whose plugin is still the one it was saved with (same position, same plugin).
"""
import copy
import time

SCENES = 4
LETTERS = "ABCD"
MAX_RAMP = 10.0          # seconds
STEP = 0.02              # ramp step (s)
TRIM_RANGE = (-24.0, 12.0)


def empty():
    return [None] * SCENES


def normalize(scenes):
    """A preset's "scenes" (missing / short / bad entries) -> a list of 4 (scene or None)."""
    out = empty()
    if isinstance(scenes, list):
        for i, s in enumerate(scenes[:SCENES]):
            if isinstance(s, dict) and isinstance(s.get("blocks"), list):
                out[i] = copy.deepcopy(s)
    return out


def label(i, scene=None):
    """'A' or 'A Lead'."""
    name = (scene or {}).get("name") or ""
    return f"{LETTERS[i]} {name}".strip() if 0 <= i < SCENES else ""


def capture(chain, skip, name="", trim=0.0):
    """A scene from the live chain. skip(block, control) -> True for controls scenes leave alone
    (library files, the pedal's own gain staging)."""
    blocks = []
    for b in chain:
        vals = {c.key: float(b.values.get(c.key, c.default)) for c in b.plugin.controls
                if not skip(b, c) and c.short_id != "bypass"}
        blocks.append({"plugin": b.plugin.uri, "values": vals, "on": bool(b.on)})
    t = min(max(float(trim), TRIM_RANGE[0]), TRIM_RANGE[1])
    return {"name": str(name)[:16], "trim": round(t, 2), "blocks": blocks}


def plan(scene, chain, skip):
    """What recalling `scene` changes: [(block, {control key: (control, from, to)}, on or None)] for the blocks it
    applies to. on is the scene's on/off when it differs from the block's, else None."""
    out = []
    for b, e in zip(chain, (scene or {}).get("blocks") or []):
        if not isinstance(e, dict) or e.get("plugin") != b.plugin.uri:
            continue
        saved = e.get("values") or {}
        moves = {}
        for c in b.plugin.controls:
            if skip(b, c) or c.short_id == "bypass" or c.key not in saved:
                continue
            frm, to = float(b.values.get(c.key, c.default)), float(saved[c.key])
            if abs(frm - to) > 1e-9:
                moves[c.key] = (c, frm, to)
        on = bool(e.get("on", True))
        out.append((b, moves, on if on != b.on else None))
    return out


def continuous(c):
    """Controls that move smoothly in a ramp (lists, switches and integers jump)."""
    return not (c.choices or c.toggled or c.integer)


def ramp_values(frm, to, c, t):
    """Value of control c at t (0..1) of the ramp, in the control's own scale (log controls move in log)."""
    if t >= 1.0:
        return to
    if not continuous(c):
        return frm
    a, b = c.to_norm(frm), c.to_norm(to)
    return c.from_norm(a + (b - a) * t)


def clamp_ramp(seconds):
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if s < 0.05 else min(s, MAX_RAMP)


class Ramp:
    """Moves values over `seconds`. tick() is called every STEP by the pedal's ramp thread; it returns
    False when the ramp is over. Cancelled when another scene or preset comes."""

    def __init__(self, items, seconds, now=None):
        self.items = items              # [(block, {control key: (control, from, to)})]
        self.seconds = max(STEP, seconds)
        self.t0 = time.monotonic() if now is None else now
        self.cancelled = False

    def values_at(self, now=None):
        t = min(1.0, ((time.monotonic() if now is None else now) - self.t0) / self.seconds)
        return t, [(b, c, ramp_values(frm, to, c, t)) for b, moves in self.items for c, frm, to in moves.values()]
