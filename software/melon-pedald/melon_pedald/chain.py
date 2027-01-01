"""Multi-FX chain: blocks, plugin categories (default order) and the DSP budget.

A preset is a chain of up to MAX_BLOCKS blocks in series. Each block is its own
mod-host instance. See docs/multifx-design.md and docs/dsp-budget.md.
"""
import collections
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field

from . import families

MAX_BLOCKS = 10
SPLIT_INST = MAX_BLOCKS     # mod-host instance of the split-output cab (never a chain block)
TUNER_INST = MAX_BLOCKS + 1 # mod-host instance of the footswitch tuner (Melon Tuner, only while tuning)
# mod-host instances chain blocks can use: twice the chain, so a preset crossfade can build the new chain
# beside the one that plays (engine.MAX_INSTANCES)
CHAIN_INSTS = list(range(MAX_BLOCKS)) + list(range(MAX_BLOCKS + 2, 2 * MAX_BLOCKS + 2))

# --- categories: where "add block" puts a plugin --------------------------------------------------
CATEGORY_ORDER = ["gate", "pitch", "filter", "dynamics", "fuzz", "drive", "amp", "cab", "synth", "mod", "delay", "reverb",
                  "eq", "player"]      # synth: after the amp and cab, which would distort it; it still gets the echoes
CATEGORY_LABEL = {"gate": "GATE", "pitch": "PITCH", "filter": "WAH", "dynamics": "COMP", "fuzz": "FUZZ", "drive": "DRIVE", "amp": "AMP",
                  "cab": "CAB", "synth": "SYNTH", "mod": "MOD", "delay": "DLY", "reverb": "REV", "eq": "EQ", "player": "PLAY",
                  "other": "FX", "tuner": "TUNE"}
CATEGORY_NAME = {"gate": "Gate", "pitch": "Pitch", "filter": "Wah", "dynamics": "Compressor", "fuzz": "Fuzz",
                 "drive": "Drive", "amp": "Amp", "cab": "Cab", "synth": "Synth", "mod": "Modulation", "delay": "Delay", "reverb": "Reverb",
                 "eq": "EQ", "player": "Player", "other": "Other", "tuner": "Tuner"}       # the type chips (app, web)

# Melon Plugins: plugin URI slug (after "melon", letters and digits only) -> category. One line per plugin.
# Plugins of other makers (Guitarix, TAP, Poly, ...) have theirs in families.THIRD_PARTY, by full URI.
CATEGORIES = {
    "gatesofdoom": "gate", "simplegate": "gate",
    "shifter": "pitch", "guitarsynth": "pitch", "monolithicsynthesis": "pitch",
    "comp": "dynamics",
    "dirt": "drive", "muffs": "fuzz",
    "nam": "amp",
    "cab": "cab",
    "chorus": "mod", "flanger": "mod", "multimod": "mod", "trem": "mod",
    "delay2290": "delay", "multidelay": "delay",
    "reverberare": "reverb",
    "graphiceq": "eq", "proeq": "eq",
    "tuner": "tuner",
    "player": "player",       # Melon Player (software/melon-player): last, the take isn't run through the effects
}


def _slug(uri):
    tail = uri.rstrip("/").rsplit("/", 1)[-1].lower()
    tail = re.sub(r"[^a-z0-9]", "", tail)
    return tail[len("melon"):] if tail.startswith("melon") else tail


def category(plugin):
    cat = families.known_category(plugin.uri) or CATEGORIES.get(_slug(plugin.uri))
    if cat:
        return cat
    if plugin.is_tuner:
        return "tuner"
    return families.class_category(plugin) or "other"


def rank(cat):
    """Position of a category in the default chain. Unknown plugins go just before Delay."""
    if cat == "tuner":
        return -1
    if cat in CATEGORY_ORDER:
        return CATEGORY_ORDER.index(cat)
    return CATEGORY_ORDER.index("delay") - 0.5


def type_rank(cat):
    """Position of a type in the plugin lists: chain order, the rest at the end."""
    return CATEGORY_ORDER.index(cat) if cat in CATEGORY_ORDER else len(CATEGORY_ORDER) + (cat == "tuner")


@dataclass(eq=False)
class Block:
    plugin: object
    inst: int                                  # mod-host instance (stays the same when the block moves)
    values: dict = field(default_factory=dict)  # control key -> value
    files: dict = field(default_factory=dict)   # control key -> library path (Melon NAM / Melon Cab)
    on: bool = True
    preset: str = ""                           # plugin preset it came from ("" = none), see plugin_presets.py
    preset_ref: dict = field(default_factory=dict)   # {"values", "files"} of that preset: for the "*" mark
    t3k: dict = field(default_factory=dict)    # control key -> {"tone_id", "model_id"} of a TONE3000 file

    @property
    def category(self):
        return category(self.plugin)

    @property
    def tag(self):
        return CATEGORY_LABEL.get(self.category, "FX")

    @property
    def short_name(self):
        return self.plugin.name.replace("Melon ", "")


def insert_position(chain, plugin):
    """Index where a new block of this plugin goes: after every block of the same or an earlier category."""
    r = rank(category(plugin))
    for i, b in enumerate(chain):
        if rank(b.category) > r:
            return i
    return len(chain)


# --- DSP budget ------------------------------------------------------------------------------------
BASELINE = 1.1          # % JACK load with no plugin (measured 2026-11-22)
CHAIN_FACTOR = 1.1      # a chain costs ~1.1 x the sum of its blocks
LIMIT = 85.0            # % peak: refuse a block above this
DEFAULT_COST = 10.0     # % for a plugin that was never benched (cautious)
# Desktop estimates (docs/dsp-budget.md) for plugins not benched on the Pi yet, when they cost more than DEFAULT_COST.
# A real bench in plugin_costs.json always wins.
ESTIMATED_COST = {"monolithicsynthesis": 15.0,   # Melon Monolithic Synthesis: ~12-15 % by mode (§10)
                  "jx10": 3.0, "dx10": 2.0, "epiano": 2.0, "piano": 4.0,   # mda synths, x86 estimates rounded up (2026-12-22)
                  "player": 1.0,                 # Melon Player: a copy and an add per sample
                  # The heaviest of ToobAmp and GxPlugins, guessed from their relative cost off the Pi (2026-12-22)
                  "toobnam": 41.2, "toobpowerstage2": 20.0, "toobconvolutionreverb": 20.0,
                  "toobconvolutionreverbstereo": 35.0, "gxguvnorguvnor": 15.0, "gxplexiplexi": 15.0}
NAM_COST = {"full": 41.2, "light": 9.1, "none": 0.9}   # Melon NAM by Model Size (bench 2026-11-22)

COST_PATHS = ["/data/plugin_costs.json", os.path.expanduser("~/plugin_costs.json")]


class CostTable:
    """Per-plugin DSP cost (% of the JACK period) from dsp_bench.py's plugin_costs.json."""

    def __init__(self, path=None):
        self.path = None
        self.costs = {}          # uri -> highest cost_peak over its variants
        self.buffer = None
        for p in ([path] if path else COST_PATHS):
            if p and os.path.exists(p):
                self.load(p)
                break

    def load(self, path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            print(f"! could not read DSP cost table {path}: {e}")
            return
        self.path = path
        self.buffer = data.get("buffer")
        for uri, entry in (data.get("plugins") or {}).items():
            peaks = [v.get("cost_peak") for v in (entry.get("variants") or {}).values()
                     if isinstance(v.get("cost_peak"), (int, float))]
            if peaks:
                self.costs[uri] = max(peaks)
        print(f"DSP cost table: {len(self.costs)} plugins from {path} (buffer {self.buffer})")

    def cost(self, block):
        """Estimated cost of a block. Melon NAM depends on its Model Size and whether a model is loaded."""
        pl = block.plugin
        if _slug(pl.uri) == "nam":
            model = pl.control("model_index")
            size = pl.control("size")
            if model is not None and block.values.get(model.key, -1) < 0 and not block.files.get(model.key):
                return NAM_COST["none"]
            light = size is not None and block.values.get(size.key, size.default) >= 0.5
            return NAM_COST["light" if light else "full"]
        return self.costs.get(pl.uri, ESTIMATED_COST.get(_slug(pl.uri), DEFAULT_COST))

    def predicted(self, blocks):
        """Expected JACK load (%) of a chain. Blocks that are off still count: switching them on
        mid-song must never overload the Pi."""
        return BASELINE + CHAIN_FACTOR * sum(self.cost(b) for b in blocks)


HIGH_LOAD = 90.0        # % of the JACK period: a reading this high is a "close call" (a late callback is near)


class DspMeter:
    """Live JACK DSP load, xruns and timing stats (python3-jack-client). Optional: None of this is needed to play.

    Timing stats (after Ardor, docs/optimization-backlog.md), since the start or the last reset():
      worst      highest JACK load seen (% of the period)
      high       readings at or over HIGH_LOAD (close calls: the next one may be late)
      xruns      late callbacks JACK reported (the audio glitched)
      xrun_ms    the longest of those delays
      period_ms  the JACK period (buffer / rate)
    The JACK load is JACK's own average over recent cycles, read 20 times a second."""

    def __init__(self, client=None):
        if client is None:
            import jack                               # ImportError -> caller runs without a meter
            client = jack.Client("melon-dsp", no_start_server=True)
        self.client = client
        self.xruns = 0
        self.reset()
        self.client.set_xrun_callback(self._xrun)
        self.client.activate()
        self.samples = collections.deque(maxlen=60)   # (time, load) for the last ~3 s
        threading.Thread(target=self._run, daemon=True, name="dsp-meter").start()

    def reset(self):
        """Start the timing stats again (the xrun count of the DSP limit keeps counting)."""
        self.worst = 0.0
        self.high = 0
        self.xruns_since = self.xruns
        self.xrun_ms = 0.0
        self.since = time.time()

    def _xrun(self, delay):
        self.xruns += 1
        try:
            self.xrun_ms = max(self.xrun_ms, float(delay) / 1000.0)    # jack-client gives microseconds
        except (TypeError, ValueError):
            pass

    def add(self, load, now=None):
        """One reading (the meter thread; also the tests)."""
        self.samples.append((time.time() if now is None else now, load))
        self.worst = max(self.worst, load)
        if load >= HIGH_LOAD:
            self.high += 1

    def _run(self):
        while True:
            try:
                self.add(self.client.cpu_load())
            except Exception:
                pass
            time.sleep(0.05)

    def stats(self):
        d = {"worst": round(self.worst, 1), "high": self.high, "late": self.xruns - self.xruns_since,
             "xrun_ms": round(self.xrun_ms, 2), "since": round(time.time() - self.since)}
        try:
            d["period_ms"] = round(1000.0 * self.client.blocksize / self.client.samplerate, 2)
            d["buffer"] = int(self.client.blocksize)
        except Exception:
            pass
        return d

    def load(self):
        return self.samples[-1][1] if self.samples else 0.0

    def peak(self, seconds=1.0):
        now = time.time()
        recent = [v for t, v in self.samples if now - t <= seconds]
        return max(recent) if recent else 0.0


def open_meter():
    try:
        m = DspMeter()
        print("DSP meter: reading JACK load")
        return m
    except Exception as e:
        print(f"DSP meter off ({e.__class__.__name__}: {e}); the chain limit uses the cost table only")
        return None
