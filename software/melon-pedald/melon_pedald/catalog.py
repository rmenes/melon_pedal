"""Finds installed LV2 plugins and reads their controls from the .ttl files.

Two kinds of controls are supported:
- LV2 parameters (lv2:Parameter / patch:writable), which JUCE plugins such as
  Melon Plugins use. Set with mod-host `patch_set`.
- Classic control input ports (most other LV2 plugins). Set with `param_set`.
"""
import math
import os
from dataclasses import dataclass, field

from . import library
from .ttl import IRI, Graph

LV2 = "http://lv2plug.in/ns/lv2core#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
DOAP = "http://usefulinc.com/ns/doap#"
PATCH = "http://lv2plug.in/ns/ext/patch#"
PPROP = "http://lv2plug.in/ns/ext/port-props#"
UNITS = "http://lv2plug.in/ns/extensions/units#"
PARAMS = "http://lv2plug.in/ns/ext/parameters#"
ATOM_SUPPORTS = "http://lv2plug.in/ns/ext/atom#supports"
MIDI_EVENT = "http://lv2plug.in/ns/ext/midi#MidiEvent"
ATOM_PATH = "http://lv2plug.in/ns/ext/atom#Path"
MOD_FILE_TYPES = "http://moddevices.com/ns/mod#fileTypes"

UNIT_SUFFIX = {
    "db": "dB", "hz": "Hz", "khz": "kHz", "mhz": "MHz", "ms": "ms", "s": "s",
    "pc": "%", "bpm": "BPM", "semitone12TET": "st", "cent": "ct", "oct": "oct",
}

MONITORED = ("playing",)   # control output ports mod-host reports (monitor_output), by symbol

DEFAULT_LV2_DIRS = [
    os.path.expanduser("~/.lv2"),
    "/usr/local/lib/lv2",
    "/usr/lib/lv2",
    "/usr/lib/aarch64-linux-gnu/lv2",
]


@dataclass
class Control:
    kind: str          # "param" (LV2 parameter, patch_set) or "port" (control port, param_set)
                       # or "path" (LV2 parameter that takes a file, patch_set with its path; see library.py)
    key: str           # parameter URI or port symbol
    label: str
    minimum: float
    maximum: float
    default: float
    unit: str = ""
    toggled: bool = False
    integer: bool = False
    logarithmic: bool = False
    choices: list = field(default_factory=list)   # [(value, label)] for enumerations
    points: list = field(default_factory=list)    # [(value, label)] names for single spots of a range ("-INF")
    lib: str = ""      # kind "path": which library its files come from (library.libraries())

    @property
    def short_id(self):
        return self.key.rsplit(":", 1)[-1].rsplit("#", 1)[-1] if self.kind != "port" else self.key

    def to_norm(self, value):
        if self.choices:
            vals = [v for v, _ in self.choices]
            idx = min(range(len(vals)), key=lambda i: abs(vals[i] - value))
            return (idx + 0.5) / len(vals)
        lo, hi = self.minimum, self.maximum
        if hi == lo:
            return 0.0
        if self.logarithmic and lo > 0:
            return math.log(value / lo) / math.log(hi / lo)
        return (value - lo) / (hi - lo)

    def from_norm(self, n):
        n = min(max(n, 0.0), 1.0)
        if self.choices:
            return self.choices[min(int(n * len(self.choices)), len(self.choices) - 1)][0]
        if self.toggled:
            return self.maximum if n >= 0.5 else self.minimum
        lo, hi = self.minimum, self.maximum
        v = lo * (hi / lo) ** n if (self.logarithmic and lo > 0) else lo + n * (hi - lo)
        return float(round(v)) if self.integer else v

    @property
    def discrete(self):
        return bool(self.choices) or self.toggled

    def format(self, value):
        for v, lab in self.choices or self.points:
            if abs(v - value) < 1e-6:
                return lab
        if self.toggled:
            return "On" if value >= 0.5 * (self.minimum + self.maximum) else "Off"
        unit = self.unit
        if unit == "Hz" and abs(value) >= 1000:
            value, unit = value / 1000, "kHz"
        if self.integer:
            txt = f"{value:.0f}"
        elif abs(value) >= 100:
            txt = f"{value:.0f}"
        elif abs(value) >= 10:
            txt = f"{value:.1f}"
        else:
            txt = f"{value:.2f}"
        if txt in ("-0.0", "-0.00", "-0"):
            txt = txt[1:]
        return f"{txt} {unit}".strip()


@dataclass
class Plugin:
    uri: str
    name: str
    bundle: str
    audio_in: list
    audio_out: list
    controls: list
    readout: str = ""      # URI of a read-only value the plugin sends (Melon Tuner: Hz)
    family: str = ""       # who made it: melon, guitarix, tap, poly, ... (families.py)
    classes: list = field(default_factory=list)   # LV2 classes (lv2:DelayPlugin, ...): fallback chain category
    monitor: list = field(default_factory=list)   # control output ports the pedal watches (Melon Player: playing)
    midi_in: list = field(default_factory=list)   # event ports that take / send MIDI notes
    midi_out: list = field(default_factory=list)

    @property
    def is_tuner(self):
        return bool(self.readout)

    @property
    def is_synth(self):
        """An instrument: no audio input, it plays the MIDI notes of a block before it."""
        return bool(self.midi_in and self.audio_out and not self.audio_in)

    def control(self, short_id):
        return next((c for c in self.controls if c.short_id == short_id), None)


def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _control(g, node, kind, key, label):
    props = set(g.objects(node, IRI(LV2 + "portProperty")))
    unit = g.value(node, IRI(UNITS + "unit"))
    unit_txt = ""
    if isinstance(unit, IRI) and unit.startswith(UNITS):
        unit_txt = UNIT_SUFFIX.get(unit[len(UNITS):], "")
    elif unit is not None:
        sym = g.value(unit, IRI(UNITS + "symbol"))
        unit_txt = str(sym) if sym else ""
    choices = []
    for sp in g.objects(node, IRI(LV2 + "scalePoint")):
        choices.append((_num(g.value(sp, IRI(RDF + "value"))), str(g.value(sp, IRI(RDFS + "label"), ""))))
    choices.sort()
    lo = _num(g.value(node, IRI(LV2 + "minimum")), 0.0)
    hi = _num(g.value(node, IRI(LV2 + "maximum")), 1.0)
    # Scale points make a list to pick from when the plugin says so, or when they cover the whole range;
    # else they only name spots of an ordinary knob (TooB: "-INF" at the bottom of a volume).
    enum = IRI(LV2 + "enumeration") in props or {lo, hi} <= {v for v, _ in choices}
    return Control(
        kind=kind, key=key, label=str(label), minimum=lo, maximum=hi,
        default=min(max(_num(g.value(node, IRI(LV2 + "default")), lo), min(lo, hi)), max(lo, hi)),
        unit=unit_txt,
        toggled=IRI(LV2 + "toggled") in props,
        integer=IRI(LV2 + "integer") in props,
        logarithmic=IRI(PPROP + "logarithmic") in props,
        choices=choices if enum else [],
        points=[] if enum else choices,
    )


def _hidden(key, label):
    return key.rsplit(":", 1)[-1].lower() == "bypass" or str(label).lower() == "bypass"


def load_bundle(path):
    """Read every .ttl in a bundle; return the plugins it describes."""
    g = Graph()
    for name in sorted(os.listdir(path)):
        if name.endswith(".ttl"):
            fp = os.path.join(path, name)
            with open(fp, encoding="utf-8") as f:
                g.parse(f.read(), base="file://" + fp)
    plugins = []
    for uri in g.subjects(IRI(RDF + "type"), IRI(LV2 + "Plugin")):
        name = g.value(uri, IRI(DOAP + "name")) or uri.rsplit("/", 1)[-1]
        audio_in, audio_out, ports, monitor, midi_in, midi_out = [], [], [], [], [], []
        for port in g.objects(uri, IRI(LV2 + "port")):
            types = set(g.objects(port, IRI(RDF + "type")))
            sym = str(g.value(port, IRI(LV2 + "symbol"), ""))
            idx = _num(g.value(port, IRI(LV2 + "index")), 0)
            is_in = IRI(LV2 + "InputPort") in types
            if IRI(LV2 + "AudioPort") in types:
                (audio_in if is_in else audio_out).append((idx, sym))
            elif IRI(MIDI_EVENT) in g.objects(port, IRI(ATOM_SUPPORTS)):
                (midi_in if is_in else midi_out).append((idx, sym))
            elif IRI(LV2 + "ControlPort") in types and not is_in:
                if sym in MONITORED:
                    monitor.append(sym)
            elif IRI(LV2 + "ControlPort") in types and is_in:
                role = g.value(port, IRI(LV2 + "designation"))
                if role is not None and not str(role).startswith(PARAMS):    # (cutoff, attack, ... are knobs)
                    continue  # host housekeeping: enabled, freewheel, ...
                props = set(g.objects(port, IRI(LV2 + "portProperty")))
                if IRI(PPROP + "notOnGUI") in props:
                    continue
                label = g.value(port, IRI(LV2 + "name"), sym)
                if not _hidden(sym, label):
                    ports.append((idx, _control(g, port, "port", sym, label)))
        params, paths, readout = [], [], ""
        for p in g.objects(uri, IRI(PATCH + "writable")):
            if str(p).rsplit(":", 1)[-1] == "readout":
                readout = str(p)          # output, not a knob
                continue
            label = g.value(p, IRI(RDFS + "label"), p.rsplit(":", 1)[-1])
            if IRI(ATOM_PATH) in g.objects(p, IRI(RDFS + "range")):
                kind = library.path_kind(str(g.value(p, IRI(MOD_FILE_TYPES), "")))
                if kind:                  # no library for its files: nothing to choose from
                    paths.append((g.first_seen.get(p, 1e9), Control(
                        "path", str(p), str(label), -1.0, float(library.MAX_INDEX), -1.0, integer=True, lib=kind)))
                continue
            if not _hidden(p, label):
                params.append((g.first_seen.get(p, 1e9), _control(g, p, "param", str(p), label)))
        controls = [c for _, c in sorted(paths, key=lambda t: t[0])]     # the file first: it matters most
        controls += [c for _, c in sorted(ports, key=lambda t: t[0])]
        controls += [c for _, c in sorted(params, key=lambda t: t[0])]
        plugins.append(Plugin(
            uri=str(uri), name=str(name), bundle=path,
            audio_in=[s for _, s in sorted(audio_in)],
            audio_out=[s for _, s in sorted(audio_out)],
            controls=controls,
            readout=readout,
            classes=[str(t) for t in g.objects(uri, IRI(RDF + "type")) if str(t) != LV2 + "Plugin"],
            monitor=monitor,
            midi_in=[s for _, s in sorted(midi_in)],
            midi_out=[s for _, s in sorted(midi_out)],
        ))
    return plugins


def scan(dirs=None, match=""):
    """All plugins in the LV2 folders whose URI or name contains `match`."""
    found = {}
    for d in dirs or DEFAULT_LV2_DIRS:
        if not os.path.isdir(d):
            continue
        for entry in sorted(os.listdir(d)):
            path = os.path.join(d, entry)
            if not (entry.endswith(".lv2") and os.path.isfile(os.path.join(path, "manifest.ttl"))):
                continue
            try:
                for p in load_bundle(path):
                    if match.lower() in (p.uri + " " + p.name).lower():
                        found.setdefault(p.uri, p)
            except Exception as e:  # a broken bundle must not stop the pedal
                print(f"  ! skipped {entry}: {e}")
    return sorted(found.values(), key=lambda p: p.name.lower())
