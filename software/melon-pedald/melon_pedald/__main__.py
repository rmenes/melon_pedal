"""melon-pedald, test version 0.6: multi-FX chain + Livtra NexFoot + mod-host + presets + remote API.

A preset is a chain of up to 10 blocks in series (docs/multifx-design.md). The knobs, the LCD
and the app's Sound screen work on the SELECTED block.

Footswitch-knobs A-D (play screen):
  turn A-D   -> parameters 1-4 of the current page (of the selected block)
  press A    -> bypass the whole pedal on/off
  press B    -> next page (wraps around)
  hold B     -> select the next block of the chain (wraps around)
  press C    -> selected block on/off
  press D    -> next plugin in the selected block
  hold C     -> save preset
  hold D     -> preset / plugin browser

Browser:  turn A = move · press A = back · press B = next tab (presets > plugin presets > plugins > audio > midi > games
          > hdmi, when Melon Desktop is installed)
          presets tab: press D = load · press C = plugins tab
          plugin presets tab (presets of the selected block's plugin, like the plugin's preset row on
          the computer): press D = load (first row: save the block's sound as a new preset)
          · press C = overwrite the selected user preset with the block's sound
          plugins tab: press D = replace the selected block · press C = add as a new block
                       turn B = family (Melon, Guitarix, TooB, ...) · turn C = type (fuzz, drive, amp, ...) · turn A = move
          games tab: turn A = choose · press D = play (Breakout, Tempest, Kaboom, Snake)
          hdmi tab: press D = start / stop the desktop on the HDMI monitor (hdmi.py)
Game:     (drawn by melon-display) turn any knob = move / steer · press B/C/D = start / pause / play again
          (Tempest: D = zapper) · press A = quit. Footswitch: tap = bypass, hold = tuner (ends the game)
Files:    (turning the Library Model / Library IR knob of Melon NAM / Melon Cab opens it)
          that knob: turn = one by one, press = open folder / choose file
          press A = up a folder / back, turn A = jump  (B and C instead when it was opened with A)
MIDI:     (browser, MIDI tab) press D = edit the mapping / add one. In the editor a button pressed on a MIDI
          controller fills in the message; turn A = line · turn D = change it · press D = save
          · press C twice = delete · press A = cancel
Save:     turn A = cursor · turn B = character · turn C = slot · press D = save · press A = cancel

GPIO (the pedal's own controls, gpio_input.py): encoders 1-4 = knobs A-D (same turn / press / hold),
footswitch press = bypass the whole pedal, hold = tuner (output muted, encoder 1 = tuning, press to leave),
LED = effect on (blinks in the tuner). Encoders are relative: no pick-up.

Game controller (gamepad.py): an X-input pad (8BitDo Ultimate C dongle) drives the pedal, the menus and the games,
plugged in at any time; mapping in gamepad.py and docs/gamepad.md.

MIDI (midi_input.py, midi_map.py, bt_midi.py): every MIDI input is read at once, USB and Bluetooth LE MIDI
controllers (paired in the app). The NexFoot's knob CCs are knobs A-D; every other Program / Control Change goes
through the MIDI map (browser -> MIDI tab, or app -> Setup -> MIDI controllers): presets, scenes, bypass, blocks,
parameters, tuner, recording...

NexFoot knobs send absolute values (0-127), so on the play screen a knob only "picks up"
a parameter once it passes the parameter's current position. Until then the
terminal says which way to turn. Lists and switches follow the knob directly.

Run (with jackd and `mod-host -n -p 5555` already running):
  python3 -m melon_pedald
  python3 -m melon_pedald --plugin chorus --capture system:capture_2
  python3 -m melon_pedald --list
"""
import argparse
import os
import re
import sys
import threading
import time

from . import (arcade, audio_io, bt_midi, catalog, families, gamepad, gpio_input, hardware, hdmi, level_meter, levels, library, midi_edit,
               midi_input, midi_map, midi_output, player, plugin_presets, rec_server, recorder, scenes, tone3000, tuner, views,
               web_auth, web_server)
from .mixer import FADE_MS, ClipWatch, Mixer
from .temp import cpu_temp
from .chain import (CHAIN_FACTOR, CHAIN_INSTS, LIMIT, MAX_BLOCKS, NAM_COST, SPLIT_INST, TUNER_INST, Block,
                    CostTable, _slug, insert_position, open_meter)
from .display import Display
from .engine import FakeEngine, Feedback, ModHost, ModHostError
from .presets import CHARSET, DEFAULT_PATH, NAME_LEN, SLOTS, PresetStore, chain_entries, chain_of, label
from .split import CAB_SLUG, SPLIT_PATH, SplitStore
from .state import STATE_PATH, StateKeeper
from .remote import RemoteHub

TURN_CC = [57, 68, 74, 89]     # NexFoot A, B, C, D (turn)
PRESS_CC = [21, 25, 26, 27]    # NexFoot A, B, C, D (press)
PRESS_LOW = True               # NexFoot sends 0 when pressed, 127 when released (--press-high: the opposite)
NAMES = "ABCD"
PICKUP_WINDOW = 3 / 127        # "close enough" to pick up a parameter
HOLD_SECONDS = 0.7
ENC_STEPS = 100                # GPIO encoders: clicks from minimum to maximum (turning fast: up to 4x)

CC_LINE = re.compile(r"Control change\s+(\d+),\s*controller\s+(\d+),\s*value\s+(\d+)")
PC_LINE = re.compile(r"Program change\s+(\d+),\s*program\s+(\d+)")
KNOB_CONTROLLERS = ["nexfoot"]  # MIDI ports whose name contains this: their knob CCs are knobs A-D (--midi-port adds)
WATCH_SECONDS = 1.5            # after adding a block: watch the live DSP load this long
TRAIL_SECONDS = 8.0            # a delay / reverb switched off with trails rings this long, then is bypassed
TRAIL_CATEGORIES = ("delay", "reverb")
# browser games tab: (id, name, what knob turns do). Played on melon-display (melon_display/<id>.py)
MIDI_SETTINGS = "midi settings"     # the row of the MIDI tab that opens midi_edit.MidiSettings
TABS = ["presets", "pp", "plugins", "audio", "midi", "games", "hdmi"]      # browser tabs, in order (hdmi: when installed)
GAMES = [("breakout", "Melon Breakout", "turn = paddle"), ("tempest", "Melon Tempest", "turn = ride the rind"),
         ("kaboom", "Melon Kaboom", "turn = catch"), ("snake", "Melon Snake", "turn = steer")]
SETTLE_FILES = 0.6             # preset crossfade: time for NAM models / IRs of the new chain to load first
SETTLE = 0.05
CLIP_FLASH = 0.15              # LED flash on a clip (s)


def clamp_level(db):
    """A preset level (dB) inside the allowed range."""
    try:
        v = float(db)
    except (TypeError, ValueError):
        v = 0.0
    return round(min(max(v, level_meter.LEVEL_RANGE[0]), level_meter.LEVEL_RANGE[1]), 2)


# The "plugin" of an empty chain (a blank preset: dry signal, no blocks yet). No controls, no ports.
EMPTY = catalog.Plugin(uri="", name="Empty", bundle="", audio_in=[], audio_out=[], controls=[])


class ChainError(RuntimeError):
    """A chain change that was refused (full chain, not enough DSP, ...). The pedal keeps playing."""


class Pedal:
    def __init__(self, engine, plugins, capture, playback, display=None, presets=None, costs=None, meter=None,
                 split=None, plugin_presets_store=None):
        self.engine = engine
        self.plugins = plugins
        self.capture = capture
        self.playback = playback
        self.display = display or Display(enabled=False)
        self.presets = presets or PresetStore()
        self.costs = costs or CostTable()
        self.meter = meter               # live JACK load (chain.DspMeter) or None
        self.chain = []                  # Blocks in signal order
        self.cur = 0                     # selected block (knobs, LCD, app Sound screen)
        self.page = 0
        self.bypassed = False
        self.last_cc = [None] * 4
        self.picked = [False] * 4
        self.last_hint = [0.0] * 4
        self.slot = None                 # preset slot the current sound came from
        self.mode = "play"               # play | browse | save
        self.tab = "presets"             # browser tab: presets | plugins | audio
        self.last_input = time.monotonic()  # screen protection: the last knob / footswitch / MIDI / app / pad input
        self.saver_state = None          # None, "saver" or "off" (LCD), see saver_check()
        self.ports = None                # audio_io.PortStore: remembered inputs/outputs per interface
        self.hdmi = hdmi.Desktop(self)   # HDMI tab: the desktop on a monitor (software/melon-desktop)
        self.io_rows = []                # audio tab rows: ("in" | "out", option)
        self.sel = 0                     # browser selection
        self.save_name = []
        self.save_cursor = 0
        self.save_slot = 0
        self.lock = threading.RLock()    # MIDI thread + hold timers
        self.down = [False] * 4
        self.consumed = [False] * 4      # press already used by a hold / mode change
        self.timers = [None] * 4
        self.readout_seen = False        # Melon Tuner: first reading arrived from mod-host
        self.libs = library.libraries()  # NAM / IR files for Melon NAM / Melon Cab
        self.fb = None                   # file browser state (mode "files")
        self.fb_closed = (None, 0.0)     # (knob, time): ignore that knob briefly after choosing
        self.split = split or SplitStore(path=None)   # split output settings (split.py)
        self.split_block = None          # the loaded split cab (a Block outside the chain) or None
        self.pp = plugin_presets_store or plugin_presets.PluginPresets()   # presets of one plugin
        self.save_kind = "chain"         # save screen: "chain" (24 slots) or "pp" (plugin preset)
        self.tuner_block = None          # footswitch tuner (hold): Melon Tuner on its own instance, output muted
        self.tuner_tuning = None         # tuning chosen there (kept while the controller runs)
        self._foot_prev = False          # bypass before the footswitch press (a hold restores it)
        self._foot_exit = False          # this press left the tuner: its hold does nothing
        self.hw = hardware.HardwareSettings(path=None)   # flip + knob mapping (main() loads the saved file)
        self.gpio_ok = False             # the GPIO controls are running
        self.hw_listener = None          # remote API: raw encoder events for the app's Setup screen
        self.hw_learn = False            # Setup screen is learning a knob: encoders only report, don't act
        self.recorder = None             # recorder.Recorder (main() makes it): takes of the output, as heard
        self.rec_server = None           # rec_server.RecServer: Wi-Fi download of the takes for the app
        self.play = player.PlayState()   # Melon Player block: playing or not (LCD header, app)
        self.mixer = None                # mixer.Mixer (melon-mix): crossfades, scene level trim, clip meter
        self.mix_side = 0                # melon-mix side the chain feeds (0 = A, 1 = B)
        self.fading = None               # preset crossfade: {"chain": old blocks, "side": their side}
        self.fade_gen = 0                # cancels the timers of an older crossfade
        self.ring = set()                # instances letting a delay / reverb ring (trails)
        self.ring_gen = {}               # instance -> generation of its trail timer
        self.input_dbu = levels.interface_dbu()   # interface level for Melon NAM calibration (or None)
        self.scenes = scenes.empty()     # the live sound's scenes (saved with the chain preset)
        self.scene = None                # scene in use (0-3) or None
        self.scene_ramp = 0.0            # seconds (0 = at once)
        self.trim = 0.0                  # level trim of the scene in use (dB, melon-mix)
        self.level = 0.0                 # the preset's level (dB, saved in the preset; level match, level_meter.py)
        self.level_meter = None          # level_meter.LevelMeter (main() makes it)
        self.ramp = None                 # scenes.Ramp running, or None
        self.clip_until = 0.0            # LED flash after a clip (time.monotonic())
        self.clips = {"in": 0, "out": 0} # clips since the start (LCD / app)
        self.t3k = None                  # tone3000.Tone3000: downloads for the app
        self.missing = []                # files a preset needs that are not on the pedal: [{"kind", "path", "tone_id", "model_id"}]
        self.midi_map = midi_map.MidiMap(path=None)   # PC / CC -> action (main() loads the saved file)
        self.midi_listener = None        # remote API: every MIDI message, for the app's MIDI screen
        self.midi_ports = {}             # MIDI inputs being read now: {"20:0": "Nexfoot MIDI", ...}
        self.midi_learn_until = 0.0      # an app is learning a button: messages only report until then
        self.midi_edit = None            # midi_edit.MidiEdit: the mapping being edited on the LCD (mode "midi")
        self.midi_out = midi_output.MidiOut(lambda: self.hw.midi_ch)   # sends the other channels on (main() opens it)
        self.midi_input = None           # midi_input.MidiInput (main() makes it)

    # --- the selected block ---
    @property
    def block(self):
        return self.chain[self.cur] if self.chain else None

    @property
    def plugin(self):
        return self.block.plugin if self.block else EMPTY

    @property
    def idx(self):
        """Index of the selected block's plugin in self.plugins."""
        b = self.block
        return next((i for i, pl in enumerate(self.plugins) if b and pl is b.plugin), 0)

    @property
    def values(self):
        return self.block.values if self.block else {}

    @property
    def files(self):
        """control key -> chosen file (path inside its library), of the selected block."""
        return self.block.files if self.block else {}

    def send(self, c, value, block=None):
        """Set control c of a block (default: the selected one) in mod-host."""
        b = block or self.block
        if player.is_transport(b.plugin, c):
            self._play_sent(b, value)
        if c.kind == "path":
            lib = self.lib_of(c)
            rel = lib.path_at(int(value)) if lib else None
            return self.engine.set_path(b.inst, c, str(lib.root / rel) if rel else "")
        return self.engine.set(b.inst, c, value)

    def notice(self, text):
        print(f"! {text}")
        self.display.notice(text)

    def layout(self):
        """The knob pages: 4 controls each, in plugin order.

        Melon Tuner is different: page 1 is the tuner screen (needle), with knob 1 = Mute,
        and its settings follow on page 2 onwards. "Display" (needle/strobe) is only for
        the plugin's own window, so it is left out.
        """
        custom = views.pages(self.plugin, self.values)      # e.g. GraphicEQ: only the bands in use
        if custom is not None:
            return [(p + [None] * 4)[:4] for p in custom] or [[None] * 4]
        controls = [c for c in self.plugin.controls if not levels.managed(self.plugin, c)]
        pages = []
        if self.plugin.is_tuner:
            mute = self.plugin.control("mute")
            pages.append([mute, None, None, None])
            controls = [c for c in controls if c is not mute and c.short_id != "display"]
        for i in range(0, len(controls), 4):
            pages.append((controls[i:i + 4] + [None] * 4)[:4])
        return pages or [[None] * 4]

    @property
    def pages(self):
        return len(self.layout())

    def relayout(self, before, control):
        """After `control` changed: if that changed the pages (GraphicEQ band mode), stay on the
        page that holds `control`, release the knobs and redraw everything. True if it did."""
        after = self.layout()
        if after == before:
            return False
        self.page = next((i for i, pg in enumerate(after) if control in pg), min(self.page, len(after) - 1))
        self.release_knobs()
        self.show_page()
        return True

    def page_controls(self):
        pages = self.layout()
        return pages[min(self.page, len(pages) - 1)]

    @property
    def tuner_visible(self):
        if self.tuner_block is not None:
            return True
        return self.plugin.is_tuner and self.page == 0 and self.mode == "play"

    def tuner_state(self):
        """Tuning, reference and mute of the tuner on screen: the footswitch tuner, else the loaded Melon Tuner."""
        tb = self.tuner_block
        plugin, values = (tb.plugin, tb.values) if tb else (self.plugin, self.values)

        def val(sid, default):
            c = plugin.control(sid)
            return values.get(c.key, default) if c else default
        idx = int(round(val("tuning", 0)))
        return {"index": idx, "tuning": tuner.tuning_name(idx), "strings": tuner.string_names(idx),
                "reference": val("reference", 440.0), "mute": True if tb else val("mute", 0) >= 0.5}

    def on_patch(self, inst, uri, value):
        """A value sent by a plugin (mod-host feedback thread)."""
        if uri == player.OUTPUT:
            with self.lock:
                return self._play_report(inst, value)
        with self.lock:
            b = self.tuner_block or self.block
            if b is None or b.inst != inst or uri != b.plugin.readout:
                return
            if not self.readout_seen:
                self.readout_seen = True
                print("tuner: readings arriving from mod-host")
            if not self.tuner_visible:
                return
            st = self.tuner_state()
            r = tuner.reading(value, st["reference"], st["index"])
        self.display.tuner(r)

    @property
    def edited(self):
        """The live sound differs from the preset it came from (with the scene in use, if any)."""
        p = self.presets.get(self.slot) if self.slot is not None else None
        if not p:
            return False
        entries = chain_of(p)
        if [b.plugin.uri for b in self.chain] != [e["plugin"] for e in entries]:
            return True
        saved_scenes = scenes.normalize(p.get("scenes"))
        if self.scenes != saved_scenes or abs(self.scene_ramp - float(p.get("scene_ramp") or 0.0)) > 1e-6:
            return True
        if abs(self.level - float(p.get("level") or 0.0)) > 0.05:
            return True
        sc = saved_scenes[self.scene] if self.scene is not None else None
        sc_blocks = (sc or {}).get("blocks") or []
        for n, (b, e) in enumerate(zip(self.chain, entries)):
            se = sc_blocks[n] if n < len(sc_blocks) and sc_blocks[n].get("plugin") == b.plugin.uri else None
            on = se.get("on", True) if se else e.get("on", True)
            if b.on != on:
                return True
            saved, saved_files = dict(e.get("values", {})), e.get("files", {})
            if se:
                saved.update(se.get("values") or {})
            for c in b.plugin.controls:
                if levels.managed(b.plugin, c) or player.is_transport(b.plugin, c):
                    continue
                if self.lib_of(c) is not None:
                    if b.files.get(c.key) != saved_files.get(c.key):
                        return True
                elif abs(b.values[c.key] - float(saved.get(c.key, c.default))) > 1e-6:
                    return True
        return False

    def scene_skip(self, b, c):
        """Controls scenes leave alone: library files, the pedal's own gain staging and Melon Player's Play."""
        return self.lib_of(c) is not None or levels.managed(b.plugin, c) or player.is_transport(b.plugin, c)

    # --- NAM / IR library (Melon NAM model_index, Melon Cab ir_index) ---
    def lib_of(self, c):
        """The Library behind control c, or None for an ordinary control."""
        kind = library.kind_of(c) if c is not None else None
        return self.libs.get(kind) if kind else None

    def lib_text(self, c, value):
        """What the LCD shows for a library control: the file name ("None" = no file)."""
        if self.lib_of(c) is None:
            return None
        return library.title(self.files.get(c.key)) if value >= 0 else "None"

    def set_file(self, c, rel, block=None):
        """Load `rel` (path inside c's library, None = no file) into a block's plugin."""
        b = block or self.block
        lib = self.lib_of(c)
        idx = lib.index_of(rel) if rel else library.NONE
        if rel and idx == library.NONE:
            print(f"! {rel} is not in {lib.root} any more")
            rel = None
        if idx >= 0 and abs(b.values.get(c.key, c.default) - idx) < 1e-9:
            self.send(c, float(library.NONE), b)   # same number: the plugin only reacts to a change
        b.values[c.key] = float(idx)
        b.files[c.key] = rel
        ids = self.t3k.ids_of(library.kind_of(c), rel) if (self.t3k and rel) else None
        if ids:
            b.t3k[c.key] = ids                  # stored with presets: the app can fetch the file again
        else:
            b.t3k.pop(c.key, None)
        if rel:
            self.missing = [m for m in self.missing if not (m["block"] == b.inst and m["key"] == c.key)]
        return self.send(c, float(idx), b)

    def _apply_files(self, values, files, block=None):
        """After loading a plugin / preset: point a block's library controls at the preset's files."""
        b = block or self.block
        lib_controls = [c for c in b.plugin.controls if self.lib_of(c) is not None]
        for lib in {id(self.lib_of(c)): self.lib_of(c) for c in lib_controls}.values():
            lib.refresh()
        for c in lib_controls:
            rel = (files or {}).get(c.key)
            if c.kind == "path" and rel is None:
                if c.key in (files or {}):                # saved with "None": the plugin may start with a file
                    self.set_file(c, None, b)
                    continue
                first = library.DEFAULT_FILES.get(c.key)
                rel = first if self.lib_of(c).index_of(first) >= 0 else None
            if rel is None and values and float(values.get(c.key, -1)) >= 0:
                rel = self.lib_of(c).path_at(int(float(values[c.key])))   # preset saved before "files"
            if rel != b.files.get(c.key) or (rel and b.values.get(c.key, -1) < 0):
                self.set_file(c, rel, b)

    # --- chain plumbing ---
    def _free_inst(self, also=()):
        used = {b.inst for b in self.chain} | {b.inst for b in (self.fading or {}).get("chain", [])} | set(also)
        return next(i for i in CHAIN_INSTS if i not in used)

    def mix_ok(self):
        return self.mixer is not None and self.mixer.ok

    def route(self):
        """Connect the chain (and, during a preset crossfade, the old chain beside it). With melon-mix the
        chain feeds one of its sides and melon-mix feeds the outputs; without it the chain feeds the outputs."""
        outs, extra, also = list(self.playback), [], []
        if self.mix_ok():
            n = max(1, min(2, len(self.playback)))
            outs = Mixer.inputs(self.mix_side, n)
            extra = list(zip(Mixer.outputs(len(self.playback[:2])), self.playback[:2]))
            extra += list(zip(self.capture[:2], Mixer.meters(len(self.capture[:2]))))
            if self.fading:
                also = [([b.inst for b in self.fading["chain"]], Mixer.inputs(self.fading["side"], n))]
        self.engine.route([b.inst for b in self.chain], self.capture, outs,
                          split=self.split_block.inst if self.split_block else None,
                          tap=TUNER_INST if self.tuner_block else None,
                          mute=self.tuner_block is not None or self.game_mute(),
                          ring={i for i in self.ring if any(b.inst == i for b in self.chain)}, extra=extra, also=also)
        self.apply_levels()
        if self.play.playing:                    # the Player block went away or was rebuilt (Play back to off)
            b = self.player_block()
            c = b.plugin.control(player.PLAY) if b else None
            if c is None or b.values.get(c.key, 0.0) < 0.5:
                self.play.stop()
                self.display.player(self.play)

    def apply_levels(self, chain=None):
        """Melon NAM gain staging (levels.py): interface level, input calibration, calibrated hand-off."""
        chain = self.chain if chain is None else chain
        for i, want in levels.targets(chain, self.input_dbu).items():
            b = chain[i]
            for sid, v in want.items():
                c = b.plugin.control(sid)
                if c is not None and abs(b.values.get(c.key, c.default) - v) > 1e-9:
                    b.values[c.key] = v
                    self.send(c, v, b)

    # --- split output: Left = chain, Right = chain + Melon Cab (split.py) ---
    def split_cab(self):
        """The Melon Cab plugin, or None when it is not installed."""
        return next((pl for pl in self.plugins if _slug(pl.uri) == CAB_SLUG), None)

    def split_status(self):
        """(available, reason when not): needs Melon Cab and a stereo output pair."""
        if self.split_cab() is None:
            return False, "Melon Cab is not installed on the pedal"
        if len(self.playback) < 2:
            return False, "needs a stereo output pair (Audio > Output)"
        return True, ""

    def _extra_blocks(self):
        """Loaded instances outside the chain that still cost DSP (the split cab)."""
        return [self.split_block] if self.split_block else []

    def _split_trial(self):
        cab = self.split_cab()
        vals = {c.key: float(self.split.values.get(c.key, c.default)) for c in cab.controls}
        return Block(cab, inst=SPLIT_INST, values=vals)

    def apply_split(self):
        """Load or unload the split cab so it matches the setting (and the output in use). Raises ChainError."""
        ok, why = self.split_status()
        want = self.split.on and ok
        if want and self.split_block is None:
            trial = self._split_trial()
            self._check_budget(self.chain, self.costs.cost(trial), extra=[trial])
            cab = trial.plugin
            try:
                self.engine.add(SPLIT_INST, cab)
            except ModHostError as e:
                raise ChainError(str(e))
            b = Block(cab, inst=SPLIT_INST)
            b.values = {c.key: c.default for c in cab.controls}
            b.files = {}
            for c in cab.controls:
                if self.lib_of(c) is None and c.key in self.split.values:
                    b.values[c.key] = float(self.split.values[c.key])
                    self.send(c, b.values[c.key], b)
            self.split_block = b
            self._apply_files(self.split.values, self.split.files, b)
            self.route()
            ir = library.title(next(iter(b.files.values()), None)) if b.files else "None"
            print(f"  split output ON: L = chain, R = chain + {cab.name} (IR {ir})")
        elif not want and self.split_block is not None:
            self.engine.remove(SPLIT_INST)
            self.split_block = None
            self.route()
            print("  split output off" + (f" ({why})" if self.split.on and why else ""))
        self.display.split(self)

    def set_split(self, on=None, control=None, value=None, file=False, path=None):
        """Change the split output: on/off, one Melon Cab control (index), or its IR file (file=True)."""
        cab = self.split_cab()
        if control is not None or file:
            if cab is None:
                raise ChainError("Melon Cab is not installed on the pedal")
            i = int(control)
            if not 0 <= i < len(cab.controls):
                raise ChainError("no such Melon Cab control")
            c = cab.controls[i]
            if file:
                if self.lib_of(c) is None:
                    raise ChainError("not a file control")
                lib = self.lib_of(c)
                if path and lib.index_of(path) < 0:
                    lib.refresh()
                if self.split_block:
                    self.set_file(c, path or None, self.split_block)
                    self.split.files[c.key] = self.split_block.files.get(c.key)
                else:
                    self.split.files[c.key] = path if (path and lib.index_of(path) >= 0) else None
            else:
                lo, hi = min(c.minimum, c.maximum), max(c.minimum, c.maximum)
                v = min(max(float(value), lo), hi)
                if c.integer or c.toggled or c.choices:
                    v = float(round(v))
                self.split.values[c.key] = v
                if self.split_block:
                    self.split_block.values[c.key] = v
                    self.send(c, v, self.split_block)
        if on is not None and bool(on) != self.split.on:
            self.split.on = bool(on)
            try:
                self.apply_split()
            except ChainError:
                self.split.on = False
                raise
            finally:
                self.split.save()
        else:
            self.split.save()
            self.display.split(self)

    def apply_bypass(self, b):
        """A block is bypassed in mod-host when it is off or the whole pedal is bypassed
        (a block letting its tail ring stays running: route() no longer feeds it)."""
        if b.inst in self.ring and not self.bypassed:
            return
        self.engine.bypass(b.inst, self.bypassed or not b.on)

    def set_bypass(self, on):
        self.bypassed = bool(on)
        self._apply_gain(20)            # bypass = the dry guitar: no preset level / scene trim
        if self.ring:                   # true bypass: no tails
            self.ring.clear()
            self.route()
        for b in self.chain:
            self.apply_bypass(b)
        print(f"*** {'BYPASS' if self.bypassed else 'EFFECT ON'} ***")
        self.display.bypass(self.bypassed)

    def _load_block(self, b, plugin, values=None, files=None):
        """(Re)load block b with `plugin` and set its values. Raises ModHostError."""
        t = time.time()
        self.engine.add(b.inst, plugin)
        b.plugin = plugin
        b.values = {c.key: c.default for c in plugin.controls}
        b.files = {}
        b.preset, b.preset_ref = "", {}
        for c in plugin.controls:
            if values and c.key in values and self.lib_of(c) is None and not player.is_transport(plugin, c):
                b.values[c.key] = float(values[c.key])
                self.send(c, b.values[c.key], b)
        self._apply_files(values, files, b)
        if self.bypassed or not b.on:
            self.apply_bypass(b)
        return (time.time() - t) * 1000

    def dsp(self):
        """DSP numbers for the LCD and the apps (% of the JACK period)."""
        d = {"predicted": round(self.costs.predicted(self.chain + self._extra_blocks()), 1), "limit": LIMIT}
        if self.meter:
            d.update(load=round(self.meter.load(), 1), peak=round(self.meter.peak(2.0), 1),
                     xruns=self.meter.xruns)
            if hasattr(self.meter, "stats"):
                d["timing"] = self.meter.stats()       # worst load, close calls, late callbacks (chain.DspMeter)
        d["clips"] = dict(self.clips)
        d["mix"] = self.mix_ok()
        t = cpu_temp()
        if t is not None:
            d["temp"] = t                    # CPU degrees C
        return d

    def _check_budget(self, new_chain, delta, extra=None):
        """Refuse a change whose predicted DSP load is over the limit.

        new_chain: the chain after the change; delta: its cost minus the current chain's cost.
        extra: instances outside the chain after the change (default: the split cab, if loaded).
        Uses the cost table, and the live JACK load when the meter runs (whichever is higher)."""
        pred = self.costs.predicted(new_chain + (self._extra_blocks() if extra is None else extra))
        if self.meter:
            pred = max(pred, self.meter.peak(2.0) + CHAIN_FACTOR * delta)
        if pred <= LIMIT:
            return
        hint = ""
        full_nam = [b for b in new_chain if self.costs.cost(b) >= NAM_COST["full"] - 1e-6]
        if full_nam:
            hint = " Tip: set Melon NAM's Model Size to Light (about 32% less)."
        raise ChainError(f"not enough DSP: the chain would need about {pred:.0f}% (limit {LIMIT:.0f}%).{hint}")

    # --- actions ---
    def load(self, idx, values=None, files=None):
        """Put plugin `idx` into the selected block (an empty chain gets its first block)."""
        new = not self.chain
        if new:
            plugin = self.plugins[idx % len(self.plugins)]
            self.chain = [Block(plugin, inst=self._free_inst())]
            self.cur = 0
        else:
            b, plugin = self.block, self.plugins[idx % len(self.plugins)]
            trial = Block(plugin, inst=b.inst, values={c.key: c.default for c in plugin.controls})
            others = [x for x in self.chain if x is not b]
            self._check_budget(others + [trial], self.costs.cost(trial) - self.costs.cost(b))
        b = self.block
        for attempt in range(len(self.plugins)):
            plugin = self.plugins[(idx + attempt) % len(self.plugins)]
            try:
                ms = self._load_block(b, plugin, values, files)
                break
            except ModHostError as e:
                print(f"! {e}")
        else:
            raise SystemExit("no plugin could be loaded")
        self.route()
        self.page = 0
        self.readout_seen = False
        self.release_knobs()
        print(f"\n=== {self.plugin.name}  ({len(self.plugin.controls)} parameters, "
              f"loaded in {ms:.0f} ms) · block {self.cur + 1}/{len(self.chain)} ===")
        self.show_page()

    def load_preset(self, slot):
        p = self.presets.get(slot)
        if not p:
            return self.blank_preset(slot)
        return self._apply_sound(p, slot, f"preset {label(slot)} {p['name']}")

    def blank_preset(self, slot):
        """An empty slot: clear the chain (dry signal) so a new sound can be built and saved there."""
        self._finish_fade()
        self._stop_ramp()
        for b in self.chain:
            self.engine.remove(b.inst)
        self.chain = []
        self.ring.clear()
        self.route()
        self.slot = slot
        self.cur = self.page = 0
        self.scenes, self.scene, self.scene_ramp = scenes.empty(), None, 0.0
        self.level = 0.0
        self._set_trim(0.0, 0)
        self.missing = []
        self.readout_seen = False
        self.release_knobs()
        print(f"\n>>> preset {label(slot)} (empty): blank chain, dry signal")
        self.show_page()
        return True

    def snapshot(self):
        """The live sound (chain, values, selected block, bypass, preset it came from, scenes): see state.py."""
        return {"slot": self.slot, "cur": self.cur, "bypassed": self.bypassed,
                "chain": chain_entries(self.chain), "scenes": self.scenes, "scene": self.scene,
                "scene_ramp": self.scene_ramp, "level": self.level}

    def restore(self, state):
        """Bring back a snapshot() (after a restart: new audio interface, crash, reboot)."""
        if not state or not state.get("chain"):
            return False
        slot = state.get("slot")
        if not (isinstance(slot, int) and self.presets.get(slot)):
            slot = None
        if not self._apply_sound(state, slot, "last sound (restored)"):
            return False
        if state.get("bypassed"):
            self.set_bypass(True)
        return True

    def _apply_sound(self, p, slot, title):
        entries = chain_of(p)
        by_uri = {pl.uri: pl for pl in self.plugins}
        missing = [e.get("plugin_name") or e["plugin"] for e in entries if e["plugin"] not in by_uri]
        if missing or not entries:
            print(f"! {title} needs {', '.join(missing) or 'a plugin'}, which is not installed")
            return False
        self._stop_ramp()
        self._finish_fade()
        self.slot = slot
        self.missing = []
        print(f"\n>>> {title}  ({len(entries)} block{'s' if len(entries) > 1 else ''})")
        if [b.plugin.uri for b in self.chain] == [e["plugin"] for e in entries]:
            for b, e in zip(self.chain, entries):     # same chain: just set the values (no gap)
                saved = e.get("values", {})
                for c in b.plugin.controls:
                    if self.lib_of(c) is not None or player.is_transport(b.plugin, c):
                        continue                  # (a take that plays keeps playing across presets)
                    v = float(saved.get(c.key, c.default))
                    if abs(v - b.values[c.key]) > 1e-9:
                        b.values[c.key] = v
                        self.send(c, v, b)
                self._apply_files(saved, e.get("files"), b)
                self._note_missing(b, e)
                self._pp_from_entry(b, e)
                if b.on != e.get("on", True):
                    self.set_block_on(b, e.get("on", True))
            self.apply_levels()
        elif self._can_crossfade(entries, by_uri):
            self._crossfade(entries, by_uri)
        else:                                         # other plugins: rebuild the chain (a short gap)
            for b in self.chain:
                self.engine.remove(b.inst)
            self.chain = []
            self.ring.clear()
            for e in entries:
                b = Block(by_uri[e["plugin"]], inst=self._free_inst(), on=e.get("on", True))
                self.chain.append(b)
                try:
                    self._load_block(b, b.plugin, e.get("values"), e.get("files"))
                    self._note_missing(b, e)
                    self._pp_from_entry(b, e)
                except ModHostError as err:
                    print(f"! {err}")
                    self.chain.remove(b)
            if not self.chain:
                raise SystemExit("no plugin of the preset could be loaded")
            self.route()
        self.scenes = scenes.normalize(p.get("scenes"))
        self.scene_ramp = scenes.clamp_ramp(p.get("scene_ramp") or 0.0)
        sc = p.get("scene")
        self.scene = sc if isinstance(sc, int) and 0 <= sc < scenes.SCENES and self.scenes[sc] else None
        self.level = clamp_level(p.get("level") or 0.0)
        self._set_trim(self.scenes[self.scene].get("trim", 0.0) if self.scene is not None else 0.0, FADE_MS)
        pred = self.costs.predicted(self.chain)
        if pred > LIMIT:
            print(f"! this preset is predicted at {pred:.0f}% DSP (limit {LIMIT:.0f}%)")
        self.cur = min(max(int(p.get("cur", 0)), 0), len(self.chain) - 1)
        self.page = 0
        self.readout_seen = False
        self.release_knobs()
        self.show_page()
        return True

    def _note_missing(self, b, e):
        """A preset's file that is not on the pedal: remember it (with its TONE3000 ids, if any) for the app."""
        for c in b.plugin.controls:
            lib = self.lib_of(c)
            want = (e.get("files") or {}).get(c.key)
            if lib is None or not want or b.files.get(c.key) == want:
                continue
            ids = (e.get("t3k") or {}).get(c.key) or {}
            self.missing.append({"kind": library.kind_of(c), "path": want, "block": b.inst,
                                 "key": c.key, "tone_id": ids.get("tone_id"), "model_id": ids.get("model_id")})
            print(f"! {b.short_name}: {want} is not on the pedal" + (" (TONE3000: the app can fetch it)" if ids else ""))

    # --- seamless preset changes: build the new chain beside the old one, then crossfade (melon-mix) ---
    def _can_crossfade(self, entries, by_uri):
        if not (self.chain and self.mix_ok() and self.tuner_block is None):
            return False
        trial = [Block(by_uri[e["plugin"]], inst=-1, values=dict(e.get("values") or {}), files=dict(e.get("files") or {}))
                 for e in entries]
        both = self.costs.predicted(self.chain + trial + self._extra_blocks())
        if self.meter:
            both = max(both, self.meter.peak(2.0) + CHAIN_FACTOR * sum(self.costs.cost(b) for b in trial))
        if both > LIMIT:
            print(f"  (no crossfade: both chains together would need about {both:.0f}% DSP)")
            return False
        return True

    def _crossfade(self, entries, by_uri):
        old, old_side = self.chain, self.mix_side
        new, taken = [], set()
        for e in entries:
            b = Block(by_uri[e["plugin"]], inst=self._free_inst(also=taken), on=e.get("on", True))
            taken.add(b.inst)
            try:
                self._load_block(b, b.plugin, e.get("values"), e.get("files"))
            except ModHostError as err:
                print(f"! {err}")
                continue
            new.append(b)
            self._note_missing(b, e)
            self._pp_from_entry(b, e)
        if not new:
            raise SystemExit("no plugin of the preset could be loaded")
        self.fading = {"chain": old, "side": old_side}
        self.chain, self.mix_side = new, 1 - old_side
        self.ring.clear()
        self.route()                       # old chain -> its side (still heard), new chain -> the other side
        self.fade_gen += 1
        gen = self.fade_gen
        settle = SETTLE_FILES if any(b.files for b in new) else SETTLE
        t = threading.Timer(settle, self._fade_start, (gen,))
        t.daemon = True
        t.start()
        print(f"  crossfade: new chain on side {'AB'[self.mix_side]}, fading in {settle * 1000:.0f} ms")

    def _fade_start(self, gen):
        with self.lock:
            if gen != self.fade_gen or not self.fading:
                return
            if not self.mixer.fade_to(self.mix_side, FADE_MS):
                return self._finish_fade()
        t = threading.Timer((FADE_MS + 30) / 1000.0, self._fade_end, (gen,))
        t.daemon = True
        t.start()

    def _fade_end(self, gen):
        with self.lock:
            if gen == self.fade_gen:
                self._finish_fade()

    def _finish_fade(self):
        """Remove the old chain of a crossfade (at once if the fade hasn't happened yet)."""
        f = self.fading
        if not f:
            return
        self.fade_gen += 1
        if self.mixer is not None and self.mixer.side != self.mix_side:
            self.mixer.fade_to(self.mix_side, 0)
        self.fading = None
        for b in f["chain"]:
            self.engine.remove(b.inst)
        self.route()

    # --- scenes (scenes.py) ------------------------------------------------------------------------
    def _set_trim(self, db, ms):
        self.trim = float(db)
        self._apply_gain(ms)

    def master_gain(self):
        """melon-mix's master gain: preset level + scene trim; unity in bypass (= the dry guitar)."""
        return 0.0 if self.bypassed else self.level + self.trim

    def _apply_gain(self, ms):
        if self.mix_ok():
            self.mixer.gain(self.master_gain(), ms)

    def set_level(self, db):
        """The preset's level (dB): level match from the app. Save the preset to keep it."""
        self.level = clamp_level(db)
        self._apply_gain(50)
        print(f"  preset level {self.level:+.1f} dB")
        if not self.mix_ok():
            self.notice("the preset level needs melon-mix (software/melon-mix)")
        self.show_page()

    def _stop_ramp(self):
        if self.ramp is not None:
            self.ramp.cancelled = True
            self.ramp = None

    def save_scene(self, n, name=""):
        n = int(n)
        if not 0 <= n < scenes.SCENES:
            raise ChainError("scenes are A to D")
        if not self.chain:
            raise ChainError("the chain is empty: add a block first")
        old = self.scenes[n]
        self.scenes[n] = scenes.capture(self.chain, self.scene_skip, name or (old or {}).get("name", ""), self.trim)
        self.scene = n
        print(f"  scene {scenes.label(n, self.scenes[n])} saved (save the preset to keep it)")
        self.show_page()

    def clear_scene(self, n):
        n = int(n)
        if not 0 <= n < scenes.SCENES:
            raise ChainError("scenes are A to D")
        self.scenes[n] = None
        if self.scene == n:
            self.scene = None
        self.show_page()

    def set_scene_trim(self, db):
        """Level trim of the scene in use (dB). Saved into that scene."""
        if self.scene is None or not self.scenes[self.scene]:
            raise ChainError("recall or save a scene first")
        db = min(max(float(db), scenes.TRIM_RANGE[0]), scenes.TRIM_RANGE[1])
        self.scenes[self.scene]["trim"] = round(db, 2)
        self._set_trim(db, 50)
        if not self.mix_ok():
            self.notice("scene level needs melon-mix (software/melon-mix)")
        self.show_page()

    def set_scene_ramp(self, seconds):
        self.scene_ramp = scenes.clamp_ramp(seconds)
        self.show_page()

    def recall_scene(self, n):
        n = int(n)
        if not 0 <= n < scenes.SCENES or not self.scenes[n]:
            raise ChainError(f"scene {scenes.LETTERS[n] if 0 <= n < 4 else n} is empty (save it in the app)")
        self._stop_ramp()
        sc = self.scenes[n]
        plan = scenes.plan(sc, self.chain, self.scene_skip)
        ramp = self.scene_ramp
        moving = []
        for b, moves, on in plan:
            if on is True:
                self.set_block_on(b, True)            # switched on at the start
            jumps = {k: m for k, m in moves.items() if not (ramp and scenes.continuous(m[0]))}
            for c, frm, to in jumps.values():
                b.values[c.key] = to
                self.send(c, to, b)
            rest = {k: m for k, m in moves.items() if k not in jumps}
            if rest:
                moving.append((b, rest))
        self.scene = n
        self._set_trim(sc.get("trim", 0.0), int(ramp * 1000) if ramp else FADE_MS)
        offs = [b for b, _, on in plan if on is False]
        print(f"  scene {scenes.label(n, sc)}" + (f" (ramp {ramp:.1f} s)" if ramp else ""))
        if moving:
            self.ramp = scenes.Ramp(moving, ramp)
            threading.Thread(target=self._run_ramp, args=(self.ramp, offs), daemon=True, name="scene-ramp").start()
        else:
            for b in offs:
                self.set_block_on(b, False)
        self.release_knobs()
        self.show_page()

    def _run_ramp(self, ramp, offs):
        while True:
            time.sleep(scenes.STEP)
            with self.lock:
                if ramp.cancelled:
                    return
                t, vals = ramp.values_at()
                for b, c, v in vals:
                    if b in self.chain and abs(b.values.get(c.key, c.default) - v) > 1e-9:
                        b.values[c.key] = v
                        self.send(c, v, b)
                if t >= 1.0:
                    for b in offs:                    # switched off at the end (trails let them ring)
                        if b in self.chain:
                            self.set_block_on(b, False)
                    if self.ramp is ramp:
                        self.ramp = None
                    if self.mode == "play":
                        self.show_page()
                    return

    def step_scene(self, delta):
        """Footswitch 2: the next / previous scene that holds something."""
        used = [i for i, sc in enumerate(self.scenes) if sc]
        if not used:
            return self.notice("no scenes in this preset (save them in the app: Sound > Scenes)")
        if self.scene in used:
            nxt = used[(used.index(self.scene) + delta) % len(used)]
        else:
            nxt = used[0] if delta > 0 else used[-1]
        self.recall_scene(nxt)

    # --- chain editing ---
    def _block_index(self, i):
        i = int(i)
        if not 0 <= i < len(self.chain):
            raise ChainError(f"no block {i + 1} (the chain has {len(self.chain)})")
        return i

    def add_block(self, plugin_idx, pos=None):
        """Add plugin `plugin_idx` as a new block: at its category's place, or at `pos`."""
        if len(self.chain) >= MAX_BLOCKS:
            raise ChainError(f"the chain is full ({MAX_BLOCKS} blocks)")
        plugin = self.plugins[int(plugin_idx)]
        b = Block(plugin, inst=self._free_inst(), values={c.key: c.default for c in plugin.controls})
        self._check_budget(self.chain + [b], self.costs.cost(b))
        pos = insert_position(self.chain, plugin) if pos is None else min(max(int(pos), 0), len(self.chain))
        xruns = self.meter.xruns if self.meter else 0
        try:
            ms = self._load_block(b, plugin)
        except ModHostError as e:
            raise ChainError(str(e))
        self.chain.insert(pos, b)
        self.route()
        print(f"\n+++ block {pos + 1}/{len(self.chain)}: {plugin.name} (loaded in {ms:.0f} ms, "
              f"predicted DSP {self.costs.predicted(self.chain):.0f}%)")
        self.select_block(pos)
        if self.meter:
            t = threading.Timer(WATCH_SECONDS, self._after_add, (b, xruns))
            t.daemon = True
            t.start()
        return pos

    def _after_add(self, b, xruns_before):
        """A moment after adding a block: take it out again if the Pi can't keep up."""
        with self.lock:
            if b not in self.chain or len(self.chain) < 2:
                return
            peak, xr = self.meter.peak(WATCH_SECONDS), self.meter.xruns - xruns_before
            if peak <= LIMIT and xr == 0:
                return
            self.remove_block(self.chain.index(b))
            self.notice(f"{b.short_name} removed again: DSP {peak:.0f}%"
                        + (f", {xr} xruns" if xr else "") + f" (limit {LIMIT:.0f}%)")

    def remove_block(self, i):
        i = self._block_index(i)
        if len(self.chain) == 1:
            raise ChainError("the last block can't be removed (load another plugin instead)")
        b = self.chain.pop(i)
        self.engine.remove(b.inst)
        self.route()
        print(f"--- removed block {i + 1}: {b.plugin.name}")
        self.select_block(min(self.cur if i > self.cur else max(self.cur - 1, 0), len(self.chain) - 1))

    def move_block(self, i, to):
        i = self._block_index(i)
        to = min(max(int(to), 0), len(self.chain) - 1)
        if i == to:
            return
        sel = self.block
        b = self.chain.pop(i)
        self.chain.insert(to, b)
        self.route()
        self.cur = self.chain.index(sel)
        print(f"<-> {b.plugin.name}: block {i + 1} -> {to + 1}")
        self.show_page()

    def block_on(self, i, on=None):
        b = self.chain[self._block_index(i)]
        self.set_block_on(b, (not b.on) if on is None else bool(on))
        print(f"  block {self.chain.index(b) + 1} {b.plugin.name}: {'ON' if b.on else 'off'}"
              + (" (letting it ring)" if b.inst in self.ring else ""))
        self.show_page()

    # --- trails: a delay / reverb switched off lets its tail ring --------------------------------
    def trails(self, b):
        return self.hw.trails and b.category in TRAIL_CATEGORIES and not self.bypassed

    def set_block_on(self, b, on):
        """Switch a block on/off. A delay or reverb switched off (trails on, the default) stops getting the
        input but keeps sounding for TRAIL_SECONDS while the dry signal goes around it; then it is bypassed."""
        was = b.on
        b.on = bool(on)
        if not b.on and player.is_player(b.plugin):
            self.player_stop()                  # Melon Player switched off: its take stops
        if b.on:
            if b.inst in self.ring:
                self.ring.discard(b.inst)
                self.route()
            self.apply_bypass(b)
        elif was and self.trails(b):
            self.ring.add(b.inst)
            gen = self.ring_gen.get(b.inst, 0) + 1
            self.ring_gen[b.inst] = gen
            self.route()
            t = threading.Timer(TRAIL_SECONDS, self._ring_end, (b, gen))
            t.daemon = True
            t.start()
        else:
            self.apply_bypass(b)

    def _ring_end(self, b, gen):
        with self.lock:
            if self.ring_gen.get(b.inst) != gen or b.inst not in self.ring:
                return
            self.ring.discard(b.inst)
            if b in self.chain:
                self.apply_bypass(b)        # bypassed first, then fed again: no burst of effect
                self.route()

    def select_block(self, i):
        self.cur = self._block_index(i)
        self.page = 0
        self.readout_seen = False
        self.release_knobs()
        self.show_page()

    def save_preset(self, slot, name):
        if not self.chain:
            raise ChainError("the chain is empty: add a block before saving")
        self.presets.put(slot, name, self.chain, self.cur,
                         extra={"scenes": self.scenes, "scene": self.scene, "scene_ramp": self.scene_ramp,
                                "level": round(self.level, 2)})
        self.slot = slot

    # --- plugin presets: the selected block's plugin, like its preset row on the computer ---
    def _pp_libs(self, b=None):
        b = b or self.block
        return {c.short_id: self.lib_of(c) for c in b.plugin.controls if self.lib_of(c) is not None}

    def _pp_ref(self, b):
        """The block's current sound, as a plugin preset would store it."""
        libs = self._pp_libs(b)
        return {"values": {c.key: b.values[c.key] for c in b.plugin.controls
                           if c.short_id not in libs and c.short_id != "bypass" and not levels.managed(b.plugin, c)},
                "files": {c.key: b.files.get(c.key) for c in b.plugin.controls if c.short_id in libs}}

    def _pp_from_entry(self, b, e):
        """After a chain preset set a block: remember the plugin preset it was saved with."""
        b.preset = str(e.get("preset") or "")
        b.preset_ref = self._pp_ref(b) if b.preset else {}

    def pp_entries(self):
        """Presets of the selected block's plugin: Default, factory, then user (plugin_presets.entries)."""
        return self.pp.entries(self.plugin) if self.chain else []

    def pp_state(self, entries=None):
        """(index in pp_entries() or -1, preset name or "", edited since it was loaded / saved)."""
        b = self.block
        if b is None or not b.preset:
            return -1, "", False
        names = [e["name"].lower() for e in (self.pp_entries() if entries is None else entries)]
        i = names.index(b.preset.lower()) if b.preset.lower() in names else -1
        ref = b.preset_ref or {}
        edited = (any(abs(b.values.get(k, v) - v) > 1e-6 * max(1.0, abs(v)) for k, v in ref.get("values", {}).items())
                  or any(b.files.get(k) != v for k, v in ref.get("files", {}).items()))
        return i, b.preset, edited

    def pp_label(self):
        """'Saw Lead' / 'Saw Lead *' (edited) / '' : shown under the preset name on the LCD."""
        _, name, edited = self.pp_state()
        return f"{name} *" if name and edited else name

    def load_plugin_preset(self, i):
        """Load entry i of pp_entries() into the selected block. Returns its name. Raises ChainError."""
        b = self.block
        if b is None:
            raise ChainError("the chain is empty: add a block first")
        entries = self.pp_entries()
        if not 0 <= int(i) < len(entries):
            raise ChainError("no such plugin preset")
        e = entries[int(i)]
        try:
            values, files = self.pp.read(b.plugin, e, self._pp_libs(b))
        except Exception as err:                     # unreadable file: say so, keep playing
            raise ChainError(f"could not read preset {e['name']}: {err}")
        trial = Block(b.plugin, inst=b.inst, values={**b.values, **values}, files={**b.files, **files})
        self._check_budget([trial if x is b else x for x in self.chain], self.costs.cost(trial) - self.costs.cost(b))
        for c in b.plugin.controls:
            if c.key in values and abs(values[c.key] - b.values.get(c.key, c.default)) > 1e-9:
                b.values[c.key] = values[c.key]
                self.send(c, values[c.key], b)
        for c in b.plugin.controls:
            if c.key in files and files[c.key] != b.files.get(c.key):
                self.set_file(c, files[c.key], b)
        self.apply_levels()                          # a plugin preset doesn't decide the gain staging
        b.preset = e["name"]
        b.preset_ref = self._pp_ref(b)
        missing = [k for k, v in files.items() if v is None and e.get("file")]
        print(f"  {b.short_name} preset: {e['name']}" + (" (its model / IR is not on the pedal)" if missing else ""))
        self.page = min(self.page, self.pages - 1)
        self.release_knobs()
        self.show_page()
        return e["name"]

    def save_plugin_preset(self, name):
        """Save the selected block's sound as a user preset of its plugin. Returns the saved name."""
        b = self.block
        if b is None:
            raise ChainError("the chain is empty: add a block first")
        try:
            path = self.pp.save(b.plugin, name, b.values, b.files, self._pp_libs(b))
        except (OSError, ValueError) as err:
            raise ChainError(f"preset not saved: {err}")
        b.preset = os.path.basename(path)[:-len(plugin_presets.EXT)]
        b.preset_ref = self._pp_ref(b)
        print(f"  saved {b.short_name} preset {b.preset}  ({path})")
        return b.preset

    def delete_plugin_preset(self, i):
        entries = self.pp_entries()
        if not 0 <= int(i) < len(entries):
            raise ChainError("no such plugin preset")
        e = entries[int(i)]
        try:
            self.pp.delete(e)
        except (OSError, ValueError) as err:
            raise ChainError(f"not deleted: {err}")
        if self.block is not None and self.block.preset.lower() == e["name"].lower():
            self.block.preset, self.block.preset_ref = "", {}
        print(f"  deleted {self.plugin.name} preset {e['name']}")
        return e["name"]

    def release_knobs(self):
        self.picked = [False] * 4

    def show_page(self):
        state = "BYPASS" if self.bypassed else "on"
        pre = ""
        if self.slot is not None:
            sp = self.presets.get(self.slot)
            pre = f"{label(self.slot)} {sp['name'] if sp else '(empty)'}{' *' if self.edited else ''} | "
        blk = f"block {self.cur + 1}/{len(self.chain)}{'' if self.block.on else ' (off)'} " if len(self.chain) > 1 else ""
        print(f"--- {pre}{blk}{self.plugin.name if self.chain else 'empty chain (dry)'} | page {self.page + 1}/{self.pages} | {state}")
        if len(self.chain) > 1:
            print("    chain: " + " > ".join(("[" if i == self.cur else "") + b.short_name + ("" if b.on else " off")
                                          + ("]" if i == self.cur else "") for i, b in enumerate(self.chain)))
        for name, c in zip(NAMES, self.page_controls()):
            if c:
                txt = self.lib_text(c, self.values[c.key]) or c.format(self.values[c.key])
                print(f"  {name}  {c.label:<22} {txt}")
            else:
                print(f"  {name}  -")
        self.display.page(self)

    def turn(self, k, cc_value):
        if self.wake():                         # the screen was asleep: this only wakes it
            self.last_cc[k] = cc_value
            return
        if self.tuner_block is not None:        # NexFoot knobs do nothing while tuning
            return
        if self.mode != "play":
            return self.menu_turn(k, cc_value)
        c = self.page_controls()[k]
        prev, self.last_cc[k] = self.last_cc[k], cc_value
        if c is None:
            return
        if self.lib_of(c) is not None:          # Library Model / Library IR: pick a file by name
            knob, t = self.fb_closed
            if knob != k or time.time() - t > 0.6:
                self.open_files(k, c)
            return
        target = cc_value / 127
        current = c.to_norm(self.values[c.key])
        if not self.picked[k] and not c.discrete:
            crossed = prev is not None and (prev / 127 - current) * (target - current) <= 0
            if abs(target - current) <= PICKUP_WINDOW or crossed:
                self.picked[k] = True
            else:
                now = time.time()
                if now - self.last_hint[k] > 1.0:
                    way = "up" if target < current else "down"
                    print(f"  {NAMES[k]}  {c.label}: turn {way} to pick up "
                          f"(knob {target:.0%}, value {current:.0%})")
                    self.last_hint[k] = now
                return
        self._set_value(k, c, c.from_norm(target))

    def _set_value(self, k, c, value):
        """Set control c (on knob k of the page) to value: mod-host, terminal, LCD and app."""
        if abs(value - self.values[c.key]) < 1e-9:
            return
        was_edited = self.edited
        before = self.layout()
        self.values[c.key] = value
        code = self.send(c, value)
        err = "" if code >= 0 else f"   ! mod-host error {code}"
        print(f"  {NAMES[k]}  {c.label:<22} {c.format(value)}{err}")
        if self.relayout(before, c):
            return
        self.display.value(k, c, value)
        if self.edited != was_edited:
            self.display.page(self, popup=False)   # EDITED chip on/off

    # --- relative knobs: the GPIO rotary encoders (delta = clicks, + = clockwise) ---
    def step(self, k, delta, accel=1):
        """One encoder click on knob k. accel (1-4, from the turning speed) only speeds up
        continuous parameters; lists, switches and menus always move one row/option per click."""
        if self.wake():                         # the screen was asleep: this only wakes it
            return
        if self.tuner_block is not None:
            if k == 0:
                self.tuner_step(delta)
            return
        if self.mode == "arcade":
            return self.arcade.send(turn=k, d=delta, a=accel)
        if self.mode == "game":                       # Melon Breakout: the knob moves the paddle
            return self.display.game("turn", d=delta * accel)
        if self.mode == "files":
            rows = self.fb["rows"]
            if k == self.fb["k"]:
                sel = self.sel + delta
            elif k == self.fb["jump"]:
                sel = self.sel + delta * max(1, len(rows) // 10)
            else:
                return
            sel = max(0, min(len(rows) - 1, sel))
            if sel != self.sel:
                self.sel = sel
                self.show_menu()
            return
        if self.mode == "midi":
            return self.midi_edit.step(k, delta, accel)
        if self.mode == "browse":
            if k == 0:
                sel = max(0, min(len(self.browser_rows()) - 1, self.sel + delta))
                if sel != self.sel:
                    self.sel = sel
                    self.show_menu()
            elif self.tab == "plugins" and k == 1:
                self.jump_rows(1 if delta > 0 else -1)
            elif self.tab == "plugins" and k == 2:
                self.jump_type(1 if delta > 0 else -1)
            return
        if self.mode == "save":
            if k == 0:
                self.save_cursor = max(0, min(NAME_LEN - 1, self.save_cursor + delta))
            elif k == 1:
                i = max(0, CHARSET.find(self.save_name[self.save_cursor]))
                self.save_name[self.save_cursor] = CHARSET[(i + delta) % len(CHARSET)]
            elif k == 2 and self.save_kind == "chain":
                self.save_slot = max(0, min(SLOTS - 1, self.save_slot + delta))
            else:
                return
            self.show_menu()
            return
        if self.mode != "play":
            return
        c = self.page_controls()[k]
        if c is None:
            return
        if self.lib_of(c) is not None:          # Library Model / Library IR: pick a file by name
            knob, t = self.fb_closed
            if knob != k or time.time() - t > 0.6:
                self.open_files(k, c)
            return
        cur = self.values[c.key]
        if c.choices:
            vals = [v for v, _ in c.choices]
            i = min(range(len(vals)), key=lambda j: abs(vals[j] - cur))
            value = vals[max(0, min(len(vals) - 1, i + delta))]
        elif c.toggled:
            value = c.maximum if delta > 0 else c.minimum
        elif c.integer and c.maximum - c.minimum <= ENC_STEPS:
            value = float(max(c.minimum, min(c.maximum, round(cur) + delta)))
        else:
            value = c.from_norm(c.to_norm(cur) + delta * accel / ENC_STEPS)
        self._set_value(k, c, value)

    # --- footswitch: press = bypass, hold = tuner with the output muted ---
    def tuner_plugin(self):
        return next((pl for pl in self.plugins if pl.is_tuner), None)

    def game_foot(self):
        """The game on screen uses the footswitch (Doom: fire)."""
        return self.mode == "arcade" and self.arcade.foot

    def game_mute(self):
        """The game on screen wants the guitar muted (Doom)."""
        a = getattr(self, "arcade", None)
        return a is not None and a.mute

    def foot_release(self):
        if self.mode == "arcade":
            self.arcade.send(foot=1, down=False)

    def foot_press(self):
        self.wake()                             # the footswitch always acts (and wakes the screen)
        if self.game_foot():
            self._foot_exit = True              # holding it goes on firing: no tuner
            return self.arcade.send(foot=1, down=True)
        if self.tuner_block is not None:
            self._foot_exit = True
            self.exit_tuner()
            return
        self._foot_exit = False
        if self.hw.fs1 == "player":              # setting: footswitch 1 plays / stops the player's take
            self._foot_prev = None
            self.player_toggle()
            return
        self._foot_prev = self.bypassed
        self.set_bypass(not self.bypassed)

    def foot_hold(self):
        if self._foot_exit or self.tuner_block is not None:
            return
        if self._foot_prev is not None and self.bypassed != self._foot_prev:   # (None: player press; the tuner stops it)
            self.set_bypass(self._foot_prev)     # the press that became a hold doesn't switch bypass
        self.enter_tuner()

    # --- footswitch 2 (V2 with two footswitches): press = next scene, hold = previous scene ---
    #     (setting "player": press = play / stop the player's take, hold = switch once / loop)
    def foot2_down(self):
        """The moment footswitch 2 goes down. Returns True when it was used (player: no waiting for the
        release, the take starts on the beat)."""
        if self.game_foot():
            self.arcade.send(foot=2, down=True)      # a short press, whatever the footswitch does next
            self.arcade.send(foot=2, down=False)
            return True
        if self.hw.fs2 != "player" or self.tuner_block is not None:
            return False
        self.player_toggle()
        return True

    def foot2_press(self):
        if self.tuner_block is not None:
            return self.exit_tuner()
        if self.hw.fs2 == "player":
            return                               # done on the way down (foot2_down)
        self.step_scene(+1)

    def foot2_hold(self):
        if self.tuner_block is not None or self.game_foot():
            return
        if self.hw.fs2 == "player":
            return self.player_mode(None)
        self.step_scene(-1)

    # --- Melon Player block: one of the recorder's takes, once or in a loop (footswitch, MIDI, app) ---
    def player_block(self):
        """The first Melon Player block of the chain, or None."""
        return next((b for b in self.chain if player.is_player(b.plugin)), None)

    def _player_needed(self):
        b = self.player_block()
        if b is None:
            self.notice("Add the Melon Player block to the chain first")
        return b

    def set_control(self, b, c, value):
        """Set control c of block b from outside the knobs (footswitch, MIDI, app): mod-host, LCD, apps."""
        if abs(b.values.get(c.key, c.default) - value) < 1e-9:
            return
        b.values[c.key] = value
        self.send(c, value, b)
        if b is self.block and self.mode == "play" and self.tuner_block is None:
            self.show_page()
        else:
            self.display.player(self.play)

    def player_play(self, mode=None):
        """Play the Player block's take from the top (mode None = the block's Mode)."""
        b = self._player_needed()
        if b is None:
            return False
        if mode:
            self.set_control(b, b.plugin.control(player.MODE), 1.0 if mode == "loop" else 0.0)
        if self.lib_of(b.plugin.control(player.TAKE)) is not None and not b.files.get(b.plugin.control(player.TAKE).key):
            self.notice("Player: choose a take first (Take knob)")
            return False
        if not b.on:
            self.set_block_on(b, True)            # pressing Play on a block that is off: switch it on
        play = b.plugin.control(player.PLAY)
        if b.values.get(play.key, 0.0) >= 0.5:    # still on (a one-shot that ended): off, then on = from the top
            b.values[play.key] = 0.0
            self.send(play, 0.0, b)
        self.set_control(b, play, 1.0)
        print(f"*** PLAY {player.mode_of(b).upper()} ({b.files.get(b.plugin.control(player.TAKE).key)}) ***")
        self.display.notice("PLAY " + ("LOOP" if player.mode_of(b) == "loop" else "ONCE"))
        return True

    def player_stop(self):
        b = self.player_block()
        if b is None:
            return False
        play = b.plugin.control(player.PLAY)
        was = self.play.playing or b.values.get(play.key, 0.0) >= 0.5
        self.set_control(b, play, 0.0)
        if was:
            print("*** player: stop ***")
            self.display.notice("Player: stop")
        return was

    def player_toggle(self, mode=None):
        """Play / stop the Player block. Returns True when it started."""
        b = self._player_needed()
        if b is None:
            return False
        if self.play.playing:
            self.player_stop()
            return False
        return self.player_play(mode)

    def player_mode(self, mode):
        """Once / loop (None = switch)."""
        b = self._player_needed()
        if b is None:
            return
        mode = mode or ("once" if player.mode_of(b) == "loop" else "loop")
        self.set_control(b, b.plugin.control(player.MODE), 1.0 if mode == "loop" else 0.0)
        self.display.notice(f"Player: {'loop' if mode == 'loop' else 'play once'}")

    def take_deleted(self, name):
        """A recording was deleted: the takes after it move up one place in the list, so every Player block
        gets its take's new position (or none, if it was this one)."""
        lib = self.libs.get("REC")
        if lib is None:
            return
        lib.refresh()
        for b in self.chain:
            c = b.plugin.control(player.TAKE) if player.is_player(b.plugin) else None
            if c is not None and b.files.get(c.key):
                rel = b.files[c.key]
                if rel == name or rel.endswith("/" + name):
                    if b is self.player_block():
                        self.player_stop()
                    rel = None
                self.set_file(c, rel, b)
        if self.mode == "play" and self.tuner_block is None:
            self.show_page()

    def _play_sent(self, b, value):
        """Play of a Player block goes to mod-host: the LCD header / app state follow."""
        if b is not self.player_block():
            return
        if value >= 0.5:
            c = b.plugin.control(player.TAKE)
            rel = b.files.get(c.key) if c else None
            lib = self.lib_of(c)
            self.play.start(player.mode_of(b), player.take_seconds(str(lib.root / rel)) if (lib and rel) else None)
        else:
            self.play.stop()
        self.display.player(self.play)

    def _play_report(self, inst, value):
        """The plugin says whether it sounds (mod-host feedback): a one-shot ended -> Play off again."""
        b = self.player_block()
        if b is None or b.inst != inst or value >= 0.5:
            return
        play = b.plugin.control(player.PLAY)
        if b.values.get(play.key, 0.0) >= 0.5:
            self.set_control(b, play, 0.0)
        elif self.play.playing:
            self.play.stop()
            self.display.player(self.play)

    # --- melon-mix came or went: connect through it / around it ---
    def mixer_changed(self, ok):
        with self.lock:
            if ok:
                self.mixer.fade_to(self.mix_side, 0)       # a restarted melon-mix starts on side A, at 0 dB
                self.mixer.gain(self.master_gain(), 0)
            else:
                self.fading and self._finish_fade()
            self.route()

    # --- TONE3000: a download asked for by the app is in the library ---
    def t3k_done(self, kind, rel, model_id=None):
        """Put the file into the blocks of the current sound that were waiting for it (a preset's missing file:
        the same path, or the same TONE3000 model under a new name)."""
        for m in list(self.missing):
            same_model = model_id not in (None, "") and str(m.get("model_id")) == str(model_id)
            if m["kind"] != kind or not (m["path"] == rel or same_model):
                continue
            b = next((x for x in self.chain if x.inst == m["block"]), None)
            c = next((c for c in b.plugin.controls if c.key == m["key"]), None) if b else None
            if c is not None:
                self.lib_of(c).refresh()
                self.set_file(c, rel, b)
                print(f"  {b.short_name}: {rel} (fetched from TONE3000)")
        if self.mode == "play":
            self.show_page()

    # --- clip indicator (melon-mix peaks >= 0.98 of full scale) ---
    def on_clip(self, where):
        """Input or output clipped: LED flash, LCD header, apps."""
        with self.lock:
            self.clips[where] = self.clips.get(where, 0) + 1
            self.clip_until = time.monotonic() + CLIP_FLASH
            print(f"! clip at the {'input' if where == 'in' else 'output'}")
            self.display.clip(where, self.clips)

    def enter_tuner(self):
        if getattr(self, "arcade", None) is not None and self.arcade.running:
            self.stop_arcade(show=False)          # holding the footswitch leaves the arcade too
        pl = self.tuner_plugin()
        if pl is None:
            return self.notice("Tuner: Melon Tuner is not installed on the pedal")
        try:
            self.engine.add(TUNER_INST, pl)
        except ModHostError as e:
            return self.notice(f"Tuner: {e}")
        b = Block(pl, inst=TUNER_INST, values={c.key: c.default for c in pl.controls})
        c = pl.control("tuning")
        if c and self.tuner_tuning is not None:
            b.values[c.key] = self.tuner_tuning
            self.send(c, self.tuner_tuning, b)
        self.tuner_block = b
        self.mode = "play"                       # leaves any menu
        self.player_stop()                       # the tuner mutes the outputs: no take playing behind it
        self.route()
        print(f"*** TUNER ({self.tuner_state()['tuning']}), output muted - press the footswitch to leave ***")
        self.display.page(self)

    def exit_tuner(self):
        if self.tuner_block is None:
            return
        self.tuner_block = None
        self.engine.remove(TUNER_INST)
        self.route()
        print("*** tuner off ***")
        self.release_knobs()
        self.show_page()

    def tuner_step(self, delta):
        """Encoder 1 in the tuner: the next / previous tuning."""
        b = self.tuner_block
        c = b.plugin.control("tuning")
        if c is None or not c.choices:
            return
        vals = [v for v, _ in c.choices]
        cur = b.values.get(c.key, c.default)
        i = min(range(len(vals)), key=lambda j: abs(vals[j] - cur))
        value = vals[max(0, min(len(vals) - 1, i + delta))]
        if value == cur:
            return
        b.values[c.key] = self.tuner_tuning = value
        self.send(c, value, b)
        print(f"  tuner: {self.tuner_state()['tuning']}")
        self.display.page(self)

    # --- physical encoders (gpio_input) -> knobs 1-4, through the hardware settings ---
    def hw_turn(self, enc, delta, accel=1):
        if self.hw_listener:
            self.hw_listener({"enc": enc, "kind": "turn", "dir": 1 if delta > 0 else -1})
        if self.hw_learn:
            return
        for k, m in enumerate(self.hw.knobs):
            if m["turn"] == enc:
                self.step(k, -delta if m["reverse"] else delta, accel)

    def hw_press(self, enc, down):
        if self.hw_listener and down:
            self.hw_listener({"enc": enc, "kind": "press"})
        if self.hw_learn and down:
            return
        for k, m in enumerate(self.hw.knobs):
            if m["press"] == enc:
                if down and not self.down[k]:
                    self.press_down(k)
                elif not down and self.down[k]:
                    self.press_up(k)

    def set_flip(self, on):
        self.hw.flip = bool(on)
        self.hw.save()
        self.display.set_flip(self.hw.flip)
        print(f"  screen {'flipped 180°' if self.hw.flip else 'not flipped'}")

    # --- screen protection (LCD image retention): saver after a while, then the panel off ---
    def wake(self):
        """Any input: restart the idle clock. True when the screen was asleep: a knob or pad input then only
        wakes it (it doesn't act). The footswitch, MIDI and the app act anyway."""
        self.last_input = time.monotonic()
        if self.saver_state is None:
            return False
        self.saver_state = None
        self.display.saver(None)
        return True

    def saver_check(self, now=None):
        """Once a second: start the saver / turn the panel off after the idle times of the hardware settings.
        Never in the tuner, a game, a save / file screen, or while recording."""
        now = time.monotonic() if now is None else now
        hw = self.hw
        busy = (self.mode not in ("play", "browse") or self.tuner_block is not None
                or bool(getattr(getattr(self, "recorder", None), "on", False)))
        if busy:
            self.last_input = now
            return
        idle = now - self.last_input
        want = None
        if hw.screen_off and idle >= hw.screen_off * 60:
            want = "off"
        elif hw.saver and idle >= hw.saver * 60:
            want = "saver"
        if want and want != self.saver_state and (want == "off" or self.saver_state is None):
            self.saver_state = want
            print(f"  screen {'saver' if want == 'saver' else 'off'} (idle {int(idle // 60)} min)")
            self.display.saver(want)

    def set_screen(self, saver=None, screen_off=None, shift=None):
        self.hw.set_screen(saver, screen_off, shift)
        self.hw.save()
        self.display.set_shift(self.hw.shift)
        self.wake()
        print(f"  screen saver {self.hw.saver or 'off'} min · screen off {self.hw.screen_off or 'off'} min · "
              f"pixel shift {'on' if self.hw.shift else 'off'}")

    def set_theme(self, key):
        self.hw.set_theme(key)
        self.hw.save()
        self.display.set_theme(self.hw.theme)
        print(f"  theme: {dict(hardware.THEMES)[self.hw.theme]}")

    def set_knob_map(self, k, turn=None, press=None, reverse=None):
        self.hw.set_knob(k, turn, press, reverse)
        self.hw.save()
        m = self.hw.knobs[int(k)]
        print(f"  knob {int(k) + 1}: turn = encoder {m['turn'] + 1}{' (reversed)' if m['reverse'] else ''}, "
              f"press = encoder {m['press'] + 1}")

    def reset_hardware(self):
        self.hw.reset()
        self.hw.save()
        self.display.set_flip(False)
        print("  hardware settings reset")

    # --- recorder: what goes to the outputs, as heard, into WAV takes ---
    def set_rec(self, on):
        r = self.recorder
        if r is None:
            raise recorder.RecorderError("recording is not available")
        if on and not r.on:
            try:
                path = r.start(self.playback)
            except recorder.RecorderError as e:
                return self.notice(str(e))
            print(f"*** REC {os.path.basename(path)} ({', '.join(self.playback[:2])}) ***")
        elif not on and r.on:
            path, secs = r.stop()
            print(f"*** recording stopped: {os.path.basename(path)}, {int(secs) // 60}:{int(secs) % 60:02d} ***")
        self.display.rec(r.since)

    def rec_ended(self, message):
        """jack_capture stopped by itself (recorder watch thread)."""
        self.notice(message)
        self.display.rec(None)

    def safely(self, fn, *args):
        """Run a control action from another thread (GPIO callbacks) like a MIDI message."""
        with self.lock:
            try:
                fn(*args)
            except ChainError as e:
                self.mode = "play"
                self.notice(str(e))
                self.show_page()

    # --- presses: A/B act at once; C/D wait to see if it is a hold ---
    def press_down(self, k):
        if self.wake():                         # the screen was asleep: this press only wakes it
            self.consumed[k] = True
            return
        self.down[k] = True
        self.consumed[k] = False
        if self.tuner_block is not None:         # any knob press leaves the tuner too
            self.consumed[k] = True
            return self.exit_tuner()
        if self.mode != "play":
            self.consumed[k] = True
            return self.menu_press(k)
        if k == 0:
            self.consumed[k] = True
            self.short_press(k)
        else:
            t = threading.Timer(HOLD_SECONDS, self._hold, (k,))
            t.daemon = True
            self.timers[k] = t
            t.start()

    def press_up(self, k):
        self.down[k] = False
        if self.mode == "arcade":
            self.arcade.send(press=k, down=False)
        if self.timers[k]:
            self.timers[k].cancel()
            self.timers[k] = None
        if not self.consumed[k] and self.mode == "play":
            self.short_press(k)
        self.consumed[k] = True

    def _hold(self, k):
        with self.lock:
            if not self.down[k] or self.consumed[k] or self.mode != "play":
                return
            self.consumed[k] = True
            self.timers[k] = None
            if k == 1:
                if len(self.chain) > 1:
                    self.select_block((self.cur + 1) % len(self.chain))
            elif k == 2:
                self.open_save()
            elif k == 3:
                self.open_browser()

    def short_press(self, k):
        if k == 0:
            self.set_bypass(not self.bypassed)
        elif k == 1:
            self.page = (self.page + 1) % self.pages
            self.release_knobs()
            self.show_page()
        elif k == 2:
            self.block_on(self.cur)
        elif k == 3:
            self.load(self.idx + 1)

    # --- browser ---
    def open_browser(self):
        self.mode, self.tab = "browse", "presets"
        self.sel = self.slot if self.slot is not None else 0
        print("\n[ presets ]  turn A = move · press D = load · press B = plugins · press A = back")
        self.show_menu()

    def browser_rows(self):
        if self.tab == "presets":
            return [self.presets.get(i) for i in range(SLOTS)]
        if self.tab == "pp":
            return [None] + self.pp_entries()          # row 0: save as a new preset
        if self.tab == "audio":
            return self.io_rows
        if self.tab == "midi":
            return [None] + self.midi_map.rules + [MIDI_SETTINGS] + self.midi_builtin()    # row 0: add a mapping
        if self.tab == "games":
            return GAMES + ([arcade.GAME] if arcade.installed() else [])
        if self.tab == "hdmi":
            return self.hdmi.rows()
        return self.plugins

    # --- games (drawn and played on melon-display; the pedal only forwards the knobs) ---
    def enter_game(self, name="breakout"):
        if name == "arcade":
            return self.start_arcade()
        game = next((g for g in GAMES if g[0] == name), GAMES[0])
        if self.tuner_block is not None:
            return
        self.mode = "game"
        print(f"*** {game[1].upper()}: {game[2]} · press knob 4 = start · press knob 1 = quit ***")
        self.display.game("start", game=game[0])

    def leave_game(self):
        self.display.game("stop")
        self.back()

    # --- Melon Arcade (arcade.py, software/melon-arcade): its own process; the pedal starts and stops it ---
    def start_arcade(self):
        if self.tuner_block is not None:
            return
        if not hasattr(self, "arcade"):
            self.arcade = arcade.Arcade(self)
        self.mode = "arcade"
        if not self.arcade.start():
            self.mode = "play"
            self.notice("Melon Arcade is not installed (software/melon-arcade/install.sh)")
            return self.show_page()
        print("*** MELON ARCADE: game controller plays · press knob 1 = quit ***")
        self.display.external(True, arcade.FRAME)

    def stop_arcade(self, show=True):
        """Leave the arcade: it saves where you were. show=False when another screen is about to come."""
        a = getattr(self, "arcade", None)
        if a is not None:
            a.stop()
        self.display.external(False)
        if self.mode == "arcade":
            self.mode = "play"
        if show:
            self.back()

    def arcade_ended(self, proc):
        """The arcade process ended by itself (its Quit, or a crash): back to the play screen."""
        a = getattr(self, "arcade", None)
        if a is not None and a.proc is proc:
            a.proc = None
            a.closed()
        if self.mode == "arcade":
            self.stop_arcade()

    # --- game controller (gamepad.py) ---
    def step_preset(self, step):
        """Previous / next saved preset (wraps, skips empty slots)."""
        slot = self._next_preset(step)
        if slot is None:
            return self.notice("No presets saved yet")
        self.mode = "play"
        if not self.load_preset(slot):
            self.notice("A plugin of this preset is not installed")

    def switch_tab(self, step):
        """Browser: next (+1) or previous (-1) tab."""
        if step > 0:
            return self.menu_press(1)
        i = TABS.index(self.tab) if self.tab in TABS else 0
        target = TABS[(i - 1) % len(TABS)]
        if target == "hdmi" and not hdmi.installed():
            target = "games"
        if target == "pp" and not self.chain:
            target = "presets"
        self.tab = TABS[(TABS.index(target) - 1) % len(TABS)]
        self.menu_press(1)

    def jump_rows(self, step):
        """Browser: plugins tab = previous / next family; other tabs = 6 rows."""
        rows = self.browser_rows()
        if self.tab == "plugins":
            grp = families.groups(self.plugins)
            gi = next((g for g, (_, s, c) in enumerate(grp) if s <= self.sel < s + c), 0)
            self.sel = grp[(gi + step) % len(grp)][1]
        else:
            self.sel = max(0, min(len(rows) - 1, self.sel + 6 * step))
        self.show_menu()

    def jump_type(self, step):
        """Plugins tab: first plugin of the next / previous type (fuzz, drive, amp, ...) of the family (wraps)."""
        _, start, count = next(g for g in families.groups(self.plugins) if g[1] <= self.sel < g[1] + g[2])
        typ = families.types(self.plugins, start, count)
        ti = next(t for t, (_, s, c) in enumerate(typ) if s <= self.sel < s + c)
        self.sel = typ[(ti + step) % len(typ)][1]
        self.show_menu()

    # --- audio inputs / outputs (any multi-channel interface) ---
    def io_options(self):
        """(input options, output options) for the interface JACK runs on (see audio_io.py)."""
        nums = [audio_io._num(x) for x in self.capture], [audio_io._num(x) for x in self.playback]
        n_in, n_out = audio_io.jack_counts(max(2, *nums[0]), max(2, *nums[1]))
        return audio_io.input_options(n_in), audio_io.output_options(n_out)

    def io_current(self):
        return audio_io.option_id(self.capture), audio_io.option_id(self.playback)

    def set_io(self, inp=None, out=None):
        """Use input option `inp` and/or output option `out` (ids like "1", "1+2"). Instant: JACK links only."""
        ins, outs = self.io_options()
        if inp is not None:
            o = audio_io.find(ins, str(inp))
            if not o:
                raise ChainError(f"no input {inp} on this interface")
            self.capture = list(o["ports"])
        if out is not None:
            o = audio_io.find(outs, str(out))
            if not o:
                raise ChainError(f"no output {out} on this interface")
            self.playback = list(o["ports"])
        if self.split.on:
            try:
                self.apply_split()          # a mono output can't carry the split (and back again)
            except ChainError as e:
                self.notice(f"split output: {e}")
        self.route()
        if self.ports:
            try:
                self.ports.put(audio_io.card(), self.capture, self.playback)
            except OSError as e:
                print(f"! could not save the audio ports ({e})")
        i, o = self.io_current()
        print(f"  audio: input {i} · output {o}  ({audio_io.card()})")
        self.display.audio(self)

    def show_menu(self):
        if self.mode == "browse":
            if self.tab == "presets":
                p = self.presets.get(self.sel)
                print(f"  > {label(self.sel)}  {p['name'] + '  (' + p.get('plugin_name', '') + ')' if p else '- empty -'}")
            elif self.tab == "audio":
                kind, o = self.io_rows[self.sel]
                print(f"  > {o['label']}")
            elif self.tab == "games":
                print(f"  > {self.browser_rows()[self.sel][1]}")
            elif self.tab == "hdmi":
                _, name, info = self.hdmi.rows()[self.sel]
                print(f"  > {name}: {info}")
            elif self.tab == "midi":
                rows = self.browser_rows()
                self.sel = min(self.sel, len(rows) - 1)
                r = rows[self.sel]
                print(f"  > {'+ new mapping' if r is None else 'channel & MIDI OUT: ' + self.midi_settings_text() if r is MIDI_SETTINGS else r['trigger'] + ' -> ' + r['text'] + ' (built in)' if 'trigger' in r else midi_map.trigger_text(r) + ' -> ' + self.midi_text(r)}")
            elif self.tab == "pp":
                rows = self.browser_rows()
                self.sel = min(self.sel, len(rows) - 1)
                e = rows[self.sel]
                print(f"  > {'+ save as new preset' if e is None else e['name'] + (' (factory)' if e['factory'] else '')}")
            else:
                pl = self.plugins[self.sel]
                print(f"  > [{families.FAMILY_LABEL.get(pl.family, 'Other')}] {pl.name}")
            self.display.browser(self)
        elif self.mode == "files":
            kind, name = self.fb["rows"][self.sel]
            where = self.fb["folder"] or "/"
            shown = {"none": "- none -", "dir": f"[{name}]"}.get(kind, name)
            print(f"  > {where}: {shown}")
            self.display.files(self)
        elif self.mode == "midi":
            self.midi_edit.show()
        elif self.mode == "save" and self.save_kind == "pp":
            name = "".join(self.save_name).strip()
            legal = plugin_presets.legal_name(name).lower()
            old = next((e for e in self.pp_entries() if not e["factory"] and e["name"].lower() == legal), None)
            where = f"{self.block.short_name} preset" + (" (replaces)" if old else "")
            print(f"  save {where}: [{name}]")
            self.display.save(self, where)
        elif self.mode == "save":
            name = "".join(self.save_name)
            old = self.presets.get(self.save_slot)
            where = f"{label(self.save_slot)} " + (f"(replaces {old['name']})" if old else "(empty)")
            print(f"  save: [{name[:self.save_cursor]}|{name[self.save_cursor]}|{name[self.save_cursor + 1:]}]  -> {where}")
            self.display.save(self, where)

    def menu_turn(self, k, v):
        if self.mode == "arcade":                     # the arcade has the controls
            return
        if self.mode == "game":                       # NexFoot: the knob's position is the paddle's
            return self.display.game("turn", abs=round(v / 127, 4))
        n = v / 128
        if self.mode == "midi":
            return self.midi_edit.turn(k, n)
        if self.mode == "files":
            prev, self.last_cc[k] = self.last_cc[k], v
            rows = self.fb["rows"]
            if k == self.fb["k"]:                          # the knob that opened it: one row per step
                if prev is None:
                    return
                sel = max(0, min(len(rows) - 1, self.sel + (v - prev)))
            elif k == self.fb["jump"]:                     # jump through the list
                sel = int(n * len(rows))
            else:
                return
            if sel != self.sel:
                self.sel = sel
                self.show_menu()
            return
        if self.mode == "browse" and self.tab == "plugins" and k in (0, 1, 2):
            # plugins come in families (families.py): B picks the family, C the type, A moves inside the family
            grp = families.groups(self.plugins)
            gi = next((g for g, (_, s, c) in enumerate(grp) if s <= self.sel < s + c), 0)
            if k == 1:
                new = min(int(n * len(grp)), len(grp) - 1)
                if new == gi:
                    return
                sel = grp[new][1]
            elif k == 2:
                typ = families.types(self.plugins, *grp[gi][1:])
                _, s, c = typ[min(int(n * len(typ)), len(typ) - 1)]
                if s <= self.sel < s + c:
                    return
                sel = s
            else:
                _, s, c = grp[gi]
                sel = s + min(int(n * c), c - 1)
            if sel != self.sel:
                self.sel = sel
                self.show_menu()
            return
        if self.mode == "browse" and k == 0:
            sel = int(n * len(self.browser_rows()))
            if sel != self.sel:
                self.sel = sel
                self.show_menu()
        elif self.mode == "save":
            if k == 0:
                self.save_cursor = int(n * NAME_LEN)
            elif k == 1:
                self.save_name[self.save_cursor] = CHARSET[int(n * len(CHARSET))]
            elif k == 2 and self.save_kind == "chain":
                self.save_slot = int(n * SLOTS)
            else:
                return
            self.show_menu()

    def menu_press(self, k):
        if self.mode == "arcade":                     # knob 1 = quit the arcade; the others are the game's
            return self.stop_arcade() if k == 0 else self.arcade.send(press=k, down=True)
        if self.mode == "game":
            return self.leave_game() if k == 0 else self.display.game("press", k=k)
        if self.mode == "files":
            return self.files_press(k)
        if self.mode == "midi":
            return self.midi_edit.press(k)
        if self.mode == "browse":
            if k == 0:
                self.back()
            elif k == 1 or (k == 2 and self.tab == "presets"):
                self.tab = {"presets": "pp", "pp": "plugins", "plugins": "audio", "audio": "midi",
                            "midi": "games", "games": "hdmi" if hdmi.installed() else "presets",
                            "hdmi": "presets"}[self.tab]
                if k == 2 or (self.tab == "pp" and not self.chain):
                    self.tab = "plugins"
                if self.tab == "pp":
                    cur, _, _ = self.pp_state()
                    self.sel = cur + 1 if cur >= 0 else 1
                elif self.tab == "plugins":
                    self.sel = self.idx
                elif self.tab == "audio":
                    ins, outs = self.io_options()
                    self.io_rows = [("in", o) for o in ins] + [("out", o) for o in outs]
                    cur_in, _ = self.io_current()
                    self.sel = next((n for n, (_, o) in enumerate(self.io_rows) if o["id"] == cur_in), 0)
                elif self.tab in ("midi", "games"):
                    self.sel = 0
                elif self.tab == "hdmi":
                    self.sel = 0
                    self.hdmi.open()
                else:
                    self.sel = self.slot or 0
                print(f"\n[ {self.tab} ]" + {"plugins": "  turn B = family · turn C = type · "
                                                        "press D = replace the selected block · "
                                                        "press C = add as a new block",
                                             "pp": f"  {self.plugin.name}: press D = load · "
                                                   "press C = overwrite a user preset",
                                             "audio": "  turn A = move · press D = use this input / output",
                                             "midi": "  turn A = move · press D = edit / add a mapping / set the channel",
                                             "games": "  press D = play",
                                             "hdmi": "  press D = start / stop the desktop on the monitor"
                                             }.get(self.tab, ""))
                self.show_menu()
            elif self.tab == "games":
                if k == 3:
                    self.enter_game(self.browser_rows()[self.sel][0])
            elif self.tab == "hdmi":
                if k == 3 and self.hdmi.rows()[self.sel][0] == "desktop":
                    message = self.hdmi.toggle()
                    if message:
                        self.notice(message)
                    self.show_menu()
            elif self.tab == "midi":
                if k == 3 and self.browser_rows()[self.sel] is MIDI_SETTINGS:
                    self.open_midi_edit(editor=midi_edit.MidiSettings(self))
                elif k == 3 and self.sel <= len(self.midi_map.rules):     # the built-in ones below are only shown
                    self.open_midi_edit(self.sel - 1 if self.sel else None)
            elif k == 2 and self.tab == "audio":
                return
            elif k == 2 and self.tab == "pp":              # overwrite the selected user preset
                e = self.browser_rows()[self.sel]
                if e is None or e["factory"]:
                    return
                self.save_plugin_preset(e["name"])
                self.show_menu()
            elif k == 3 and self.tab == "pp":
                e = self.browser_rows()[self.sel]
                if e is None:
                    return self.open_save("pp")
                self.mode = "play"
                self.load_plugin_preset(self.sel - 1)
            elif k == 2:                                   # plugins tab: add as a new block
                self.mode = "play"
                self.add_block(self.sel)
            elif k == 3 and self.tab == "audio":
                kind, o = self.io_rows[self.sel]
                self.set_io(**{"inp" if kind == "in" else "out": o["id"]})
                self.show_menu()
            elif k == 3:
                if self.tab == "presets":
                    self.mode = "play"
                    self.load_preset(self.sel)
                else:
                    self.mode = "play"
                    self.load(self.sel)
        elif self.mode == "save":
            if k == 0:
                print("  save cancelled")
                self.back()
            elif k == 3 and self.save_kind == "pp":
                name = "".join(self.save_name).strip() or self.block.short_name
                try:
                    self.save_plugin_preset(name)
                except ChainError as e:
                    self.notice(str(e))
                self.back()
            elif k == 3:
                name = "".join(self.save_name).strip() or self.plugin.name
                try:
                    self.save_preset(self.save_slot, name)
                    print(f"  saved {label(self.save_slot)} {name}")
                except ChainError as e:
                    self.notice(str(e))
                self.back()

    # --- MIDI map on the LCD (browser, MIDI tab) ---
    def open_midi_edit(self, i=None, editor=None):
        """Edit rule i of the MIDI map, or a new one (None), or what `editor` edits (midi_edit.MidiSettings)."""
        self.mode, self.midi_edit = "midi", editor or midi_edit.MidiEdit(self, i)
        print(f"\n[ {editor.title} ]  turn A = line · turn D = change · press D = save · press A = cancel" if editor else
              "\n[ MIDI mapping ]  press a button on the controller, or turn A = line · turn D = change · "
              "press D = save · press C twice = delete · press A = cancel")
        self.show_menu()

    def close_midi_edit(self, sel=None):
        """Back to the list of mappings (sel = the row to stand on)."""
        self.mode, self.tab, self.midi_edit = "browse", "midi", None
        self.sel = max(0, min(len(self.midi_map.rules) + 1, self.sel if sel is None else sel))
        self.show_menu()

    def midi_map_changed(self):
        """The map changed (LCD or app): apps get the new one, an open list on the LCD is redrawn."""
        self.display.midi_map(self)
        if self.mode == "browse" and self.tab == "midi":
            self.show_menu()

    # --- the pedal's MIDI channel and MIDI OUT (midi_output.py) ---
    def set_midi(self, ch=None, out=None):
        self.hw.set_midi(ch, out)
        self.hw.save()
        if out is not None:
            self.midi_out.select(self.hw.midi_out)
        print(f"  MIDI: {self.midi_settings_text()}")
        self.midi_map_changed()

    def midi_settings_text(self):
        out = self.hw.midi_out
        return (f"ch {self.hw.midi_ch or 'any'} · "
                + {"": "OUT off", midi_output.JACK: "OUT jack"}.get(out, out.removeprefix(midi_output.USB)))

    def midi_other_channel(self, ch):
        """Channel ch (0 = any) is not for this pedal."""
        return bool(self.hw.midi_ch and ch and ch != self.hw.midi_ch)

    def midi_unused(self, i):
        """Rule i of the map never fires."""
        return self.midi_map.shadowed(i) or self.midi_other_channel(self.midi_map.rules[i]["ch"])

    def plugin_by_uri(self, uri):
        return next((pl for pl in self.plugins if pl.uri == uri), None)

    def midi_params(self, plugin):
        """The controls a MIDI rule may move: not library files, the pedal's own gain staging or Player's Play."""
        return [c for c in plugin.controls if self.lib_of(c) is None and not levels.managed(plugin, c)
                and not player.is_transport(plugin, c)]

    def midi_builtin(self):
        """What MIDI does without any rule, for the lists on the LCD and in the apps (shown, not edited):
        the NexFoot's knobs, and Program Changes no rule takes (the Program Change setting)."""
        names = [n for n in KNOB_CONTROLLERS if not any(o != n and o in n for o in KNOB_CONTROLLERS)]
        src = ", ".join("NexFoot" if n == "nexfoot" else n for n in names)
        push = [("Bypass on / off",), ("Next knob page", "Select next block"), ("Block on / off", "Save preset"),
                ("Next plugin", "Open browser")]       # press, hold (short_press, _hold)
        rows = [("cc", cc, f"Turn knob {i + 1}", src) for i, cc in enumerate(TURN_CC)]
        rows += [("cc", cc, text, src, how) for cc, does in zip(PRESS_CC, push)
                 for text, how in zip(does, (" press", " hold"))]
        rows.append(("pc", -1, {"chain": f"Load preset (0-{SLOTS - 1})", "plugin": "Load plugin preset",
                                "scene": "Scene A-D", "off": "Nothing (off)"}[self.hw.pc], ""))
        return [{"type": typ, "num": num, "text": text, "src": who,
                 "trigger": f"CC {num}{''.join(how)}" if typ == "cc" else "Other PCs"}
                for typ, num, text, who, *how in rows]

    def midi_text(self, rule):
        """What a rule does, with the names on the pedal: 'Delay 2290: Mix 0-100%'."""
        def slot_text(i):
            p = self.presets.get(i)
            return f"{label(i)} {p['name']}" if p else f"{label(i)} (empty)"

        def plugin_text(uri):
            pl = self.plugin_by_uri(uri)
            return pl.name.replace("Melon ", "") if pl else midi_map.plugin_name(uri)

        def param_text(uri, key):
            pl = self.plugin_by_uri(uri)
            c = next((c for c in pl.controls if c.key == key), None) if pl else None
            return c.label if c else key.rsplit(":", 1)[-1].rsplit("#", 1)[-1]
        return midi_map.action_text(rule, slot_text, plugin_text, param_text)

    def _midi_block(self, rule):
        """The block a rule means: the first one with its plugin, or the one at its position. None = not there."""
        if rule.get("plugin"):
            return next((b for b in self.chain if b.plugin.uri == rule["plugin"]), None)
        return self.chain[rule["slot"]] if rule["slot"] < len(self.chain) else None

    def midi_param(self, rule, value):
        """Rule "param" (CC value 0-127 -> lo-hi) or "param_toggle" (each press: the other end)."""
        b = self._midi_block(rule)
        c = next((c for c in self.midi_params(b.plugin) if c.key == rule["param"]), None) if b else None
        if c is None:                               # not in this preset: a pedal being moved stays quiet
            if rule["action"] == "param_toggle":
                self.notice(f"{self.midi_text(rule)}: not in this chain")
            return
        lo, hi = rule["lo"] / 100, rule["hi"] / 100
        if rule["action"] == "param":
            n = lo + (hi - lo) * value / 127
        else:
            now = c.to_norm(b.values.get(c.key, c.default))
            n = lo if abs(now - hi) < abs(now - lo) else hi
        v = c.from_norm(n)
        if abs(v - b.values.get(c.key, c.default)) < 1e-9:
            return
        was_edited = self.edited
        live = self.mode == "play" and self.tuner_block is None
        before = self.layout() if b is self.block else None
        b.values[c.key] = v
        self.send(c, v, b)
        if b is self.block:
            if live and self.relayout(before, c):
                return
            page = self.page_controls()
            if live and c in page:
                self.picked[page.index(c)] = False  # the knob must pick the new value up again
                self.display.value(page.index(c), c, v)
            else:
                self.display.param(c, v)
        if live and self.edited != was_edited:
            self.display.page(self, popup=False)

    # --- file browser (Melon NAM models, Melon Cab IRs) ---
    def open_files(self, k, c):
        lib = self.lib_of(c)
        lib.refresh()                       # pick up files from a USB import
        cur = self.files.get(c.key)
        self.mode = "files"
        # The knob that opened the browser scrolls (turn) and chooses (press).
        # "Up / back" and "jump" go to A, or to B and C when the browser was opened with A.
        back, jump = (1, 2) if k == 0 else (0, 0)
        self.fb = {"k": k, "back": back, "jump": jump, "c": c, "lib": lib,
                   "folder": library.folder_of(cur), "rows": []}
        self._fb_list(("file", cur.rsplit("/", 1)[-1]) if cur else ("none", None))
        print(f"\n[ {c.label} ]  turn {NAMES[k]} = one by one · press {NAMES[k]} = open / choose · "
              f"press {NAMES[back]} = up / back · turn {NAMES[jump]} = jump")
        self.show_menu()

    def _fb_list(self, select=None):
        fb = self.fb
        dirs, files = fb["lib"].list_folder(fb["folder"])
        if fb["folder"] and not dirs and not files:     # folder gone (files deleted): back to the top
            fb["folder"] = ""
            dirs, files = fb["lib"].list_folder("")
        rows = [] if fb["folder"] else [("none", None)]
        rows += [("dir", d) for d in dirs] + [("file", f) for f in files]
        fb["rows"] = rows
        self.sel = rows.index(select) if select in rows else 0

    def files_press(self, k):
        fb = self.fb
        if k == fb["back"]:                                # up a folder, or back at the top
            if fb["folder"]:
                parent, _, name = fb["folder"].rpartition("/")
                fb["folder"] = parent
                self._fb_list(("dir", name))
                self.show_menu()
            else:
                self.close_files()
        elif k == fb["k"]:                                 # open the folder / choose the file
            kind, name = fb["rows"][self.sel]
            if kind == "dir":
                fb["folder"] = f"{fb['folder']}/{name}" if fb["folder"] else name
                self._fb_list()
                self.show_menu()
            else:
                rel = None if kind == "none" else (f"{fb['folder']}/{name}" if fb["folder"] else name)
                code = self.set_file(fb["c"], rel)
                err = "" if code >= 0 else f"   ! mod-host error {code}"
                print(f"  {fb['c'].label}: {rel or 'none'}{err}")
                self.close_files()

    def close_files(self):
        self.fb_closed = (self.fb["k"], time.time())
        self.fb = None
        self.back()

    def open_save(self, kind="chain"):
        self.mode, self.save_kind = "save", kind
        if kind == "pp":                 # a plugin preset: name only (no slot)
            _, cur, _ = self.pp_state()
            user = {e["name"] for e in self.pp_entries() if not e["factory"]}
            name = (cur if cur in user else self.block.short_name)[:NAME_LEN]
            self.save_name = list(name.ljust(NAME_LEN))
            self.save_cursor = min(len(name.rstrip()), NAME_LEN - 1)
            print(f"\n[ save {self.plugin.name} preset ]  turn A = cursor · B = letter · press D = save · press A = cancel")
            return self.show_menu()
        cur = self.presets.get(self.slot) if self.slot is not None else None
        name = (cur["name"] if cur else self.plugin.name.replace("Melon ", ""))[:NAME_LEN]
        self.save_name = list(name.ljust(NAME_LEN))
        self.save_cursor = min(len(name.rstrip()), NAME_LEN - 1)
        empty = self.presets.first_empty()
        self.save_slot = self.slot if self.slot is not None else (empty if empty is not None else 0)
        print("\n[ save ]  turn A = cursor · B = letter · C = slot · press D = save · press A = cancel")
        self.show_menu()

    def back(self):
        self.mode = "play"
        self.release_knobs()
        self.show_page()

    def program_change(self, program):
        """MIDI Program Change no rule takes, as set in the hardware settings ("pc", hardware.py)."""
        self.wake()
        mode = self.hw.pc
        if mode == "off":
            return
        if mode == "chain":
            if program >= SLOTS:
                return self.notice(f"Program Change {program}: there are {SLOTS} presets (0-{SLOTS - 1})")
            if not self.presets.get(program):          # no blank chain from MIDI in the middle of a song
                return self.notice(f"Program Change {program}: preset {label(program)} is empty")
            if self.tuner_block is not None:
                self.exit_tuner()
            self.mode = "play"
            print(f"  MIDI Program Change {program} -> preset {label(program)}")
            if not self.load_preset(program):
                self.notice("a plugin of this preset is not installed")
        elif mode == "plugin":
            entries = self.pp_entries()
            if not 0 <= program < len(entries):
                return self.notice(f"Program Change {program}: {self.plugin.name} has {len(entries)} presets")
            self.mode = "play"
            print(f"  MIDI Program Change {program} -> {self.plugin.name} preset {entries[program]['name']}")
            self.load_plugin_preset(program)
        elif mode == "scene":
            self.recall_scene(program % scenes.SCENES)

    def midi(self, line, src=""):
        """One aseqdump line from MIDI port `src` (its name; "" = stdin / unknown).

        With a pedal channel set (hw.midi_ch), messages on other channels do nothing here (midi_output.py sends them on).
        The NexFoot's knob CCs turn / press knobs A-D; every other Control / Program Change goes
        through the MIDI map (midi_map.py): presets, scenes, bypass. A Program Change no rule takes
        does what the Program Change setting says (hw.pc: chain preset / plugin preset / scene / off)."""
        m = CC_LINE.search(line)
        pc = None if m else PC_LINE.search(line)
        if not m and not pc:
            return
        with self.lock:
            try:
                if m:
                    ch, cc, value = map(int, m.groups())
                    event = {"src": src, "type": "cc", "ch": ch + 1, "num": cc, "value": value,
                             "own": not self.midi_other_channel(ch + 1)}
                    if self.midi_listener:
                        self.midi_listener(event)
                    if not event["own"]:
                        return
                    if self._knob_source(src) and (cc in TURN_CC or cc in PRESS_CC):
                        if cc in TURN_CC:
                            self.turn(TURN_CC.index(cc), value)
                        else:
                            k = PRESS_CC.index(cc)
                            pressed = value < 64 if PRESS_LOW else value >= 64
                            if pressed and not self.down[k]:
                                self.press_down(k)
                            elif not pressed and self.down[k]:
                                self.press_up(k)
                        return
                    rule = self.midi_map.match("cc", ch + 1, cc, value, src)
                    if self._midi_learning(event):
                        return
                    program = None
                else:
                    ch, program = map(int, pc.groups())
                    event = {"src": src, "type": "pc", "ch": ch + 1, "num": program, "value": 0,
                             "own": not self.midi_other_channel(ch + 1)}
                    if self.midi_listener:
                        self.midi_listener(event)
                    if not event["own"] or self._midi_learning(event):
                        return
                    rule = self.midi_map.match("pc", ch + 1, program, 0, src)
                    if rule is None:                  # no rule for it: the Program Change setting (Setup)
                        return self.program_change(program)
                if rule:
                    self.midi_action(rule, program, src, event["value"])
            except ChainError as e:
                self.mode = "play"
                self.notice(str(e))
                self.show_page()

    def _midi_learning(self, event):
        """A mapping is being edited: the message only fills it in, it does nothing on the pedal."""
        if self.mode == "midi" and self.midi_edit is not None:
            self.wake()
            self.midi_edit.learn(event)
            return True
        return time.monotonic() < self.midi_learn_until

    @staticmethod
    def _knob_source(src):
        """The controller whose knob CCs are the pedal's knobs A-D (the NexFoot), or stdin."""
        s = (src or "").lower()
        return not s or any(k in s for k in KNOB_CONTROLLERS)

    def midi_action(self, rule, program=None, src="", value=127):
        """Do what a MIDI map rule says (under the pedal lock). value = the CC's value (parameters, knobs)."""
        self.wake()
        act = rule["action"]
        if act == "knob":
            return self.turn(rule["slot"], value)
        if act == "param":                          # an expression pedal: no log line per message
            return self.midi_param(rule, value)
        who = f" ({src})" if src else ""
        if act in ("bypass", "bypass_on", "bypass_off"):
            if self.tuner_block is not None:
                self.exit_tuner()
            on = {"bypass": not self.bypassed, "bypass_on": True, "bypass_off": False}[act]
            print(f"MIDI{who}: {midi_map.describe(rule)}")
            self.set_bypass(on)
            return
        if act.startswith("player"):
            print(f"MIDI{who}: {midi_map.describe(rule)}")
            if self.tuner_block is not None:
                self.exit_tuner()
            if act == "player":
                self.player_toggle()
            elif act == "player_stop":
                self.player_stop()
            else:                                   # player_once / player_loop: from the top in that mode
                self.player_play("once" if act == "player_once" else "loop")
            return
        if act in ("block", "block_on", "block_off", "param_toggle", "scene_next", "scene_prev", "page_next",
                   "block_next", "tuner", "rec"):
            print(f"MIDI{who}: {midi_map.describe(rule)}")
            return self._midi_function(act, rule)
        if act == "scene":
            print(f"MIDI{who}: {midi_map.describe(rule)}")
            if self.tuner_block is not None:
                self.exit_tuner()
            self.mode = "play"
            self.recall_scene(rule["slot"])
            return
        if act == "preset_next" or act == "preset_prev":
            slot = self._next_preset(1 if act == "preset_next" else -1)
            if slot is None:
                return self.notice("No presets saved yet")
        else:                                       # "preset": a fixed slot
            slot = rule["slot"]
        if not self.presets.get(slot):
            return self.notice(f"Preset {label(slot)} is empty")
        print(f"MIDI{who}: {midi_map.describe(rule, label)} -> {label(slot)}")
        if self.tuner_block is not None:
            self.exit_tuner()
        self.mode = "play"
        if not self.load_preset(slot):
            self.notice("A plugin of this preset is not installed")

    def _midi_function(self, act, rule):
        if act == "param_toggle":
            return self.midi_param(rule, 127)
        if act == "rec":
            if self.recorder is None:
                return self.notice("recording is not available")
            return self.set_rec(not (self.recorder and self.recorder.on))
        if self.tuner_block is not None:
            self.exit_tuner()
            if act == "tuner":
                return
        elif act == "tuner":
            return self.enter_tuner()
        self.mode = "play"
        if act in ("scene_next", "scene_prev"):
            self.step_scene(1 if act == "scene_next" else -1)
        elif act == "page_next":
            self.page = (self.page + 1) % self.pages
            self.release_knobs()
            self.show_page()
        elif act == "block_next":
            if self.chain:
                self.select_block((self.cur + 1) % len(self.chain))
        else:
            b = self._midi_block(rule)
            if b is None:
                return self.notice(f"{self.midi_text(rule)}: not in this chain")
            self.block_on(self.chain.index(b), {"block": None, "block_on": True, "block_off": False}[act])

    def _next_preset(self, step):
        """The next / previous saved preset from the current one (wraps; empty slots are skipped)."""
        start = self.slot if self.slot is not None else (-1 if step > 0 else 0)
        for n in range(1, SLOTS + 1):
            slot = (start + step * n) % SLOTS
            if self.presets.get(slot):
                return slot
        return None

def main():
    ap = argparse.ArgumentParser(prog="melon_pedald", description="Melon pedal test controller (NexFoot + mod-host)")
    ap.add_argument("--plugin", default="", help="start with the plugin whose name/URI contains this text")
    ap.add_argument("--preset", type=int, help="start with this preset (1-24)")
    ap.add_argument("--match", default="", help="only offer plugins whose name/URI contains this text (default: all)")
    ap.add_argument("--lv2-dir", action="append", help="LV2 folder to scan (default: ~/.lv2 and system folders)")
    ap.add_argument("--midi-port", default="Nexfoot MIDI:1",
                    help="the controller whose knob CCs are knobs A-D (its ALSA client name counts; every "
                         "MIDI input is read, the others go through the MIDI map)")
    ap.add_argument("--capture", default=None,
                    help="JACK input(s), comma separated (default: the last choice for this interface, "
                         "else melon-audio's)")
    ap.add_argument("--playback", default=None,
                    help="JACK outputs (default: the last choice for this interface, else melon-audio's)")
    ap.add_argument("--turn-cc", default=",".join(map(str, TURN_CC)),
                    help="CC numbers of knobs A,B,C,D when turned (check with aseqdump)")
    ap.add_argument("--press-cc", default=",".join(map(str, PRESS_CC)),
                    help="CC numbers of knobs A,B,C,D when pressed (check with aseqdump)")
    ap.add_argument("--press-high", action="store_true",
                    help="controller sends 127 when a knob is pressed and 0 when released (NexFoot: the opposite)")
    ap.add_argument("--port", type=int, default=5555, help="mod-host TCP port")
    ap.add_argument("--feedback-port", type=int, default=0,
                    help="mod-host feedback port (default: --port + 1, i.e. mod-host -f 5556)")
    ap.add_argument("--presets", default=DEFAULT_PATH, help="preset file")
    ap.add_argument("--state", default=STATE_PATH,
                    help="file that keeps the live sound across restarts ('' = start fresh every time)")
    ap.add_argument("--costs", default=None,
                    help="DSP cost table from dsp_bench.py (default: /data/plugin_costs.json, then ~/plugin_costs.json)")
    ap.add_argument("--no-dsp-meter", action="store_true",
                    help="don't read the live JACK load (the chain limit then uses the cost table only)")
    ap.add_argument("--list", action="store_true", help="list plugins and their parameters, then exit")
    ap.add_argument("--fake", action="store_true", help="no mod-host: print the commands instead")
    ap.add_argument("--stdin", action="store_true", help="read aseqdump-style lines from stdin instead of MIDI")
    ap.add_argument("--no-lcd", action="store_true", help="don't send state to the melon-display service")
    ap.add_argument("--remote-port", type=int, default=5601,
                    help="local TCP port of the remote API used by melon-ble / apps (0 = off)")
    ap.add_argument("--rec-http-port", type=int, default=rec_server.PORT,
                    help="port of the Wi-Fi download of recordings for the app (0 = off)")
    ap.add_argument("--web-port", type=int, default=web_server.PORT,
                    help="port of the web interface for browsers on the same network (0 = off)")
    ap.add_argument("--rec-dir", default="",
                    help="folder for recordings (default /data/media/Recordings, else ~/Recordings)")
    ap.add_argument("--no-gamepad", action="store_true", help="don't look for a game controller (gamepad.py)")
    ap.add_argument("--no-gpio", action="store_true",
                    help="don't use the pedal's own encoders / footswitch / LED on the GPIO pins")
    ap.add_argument("--gpio-encoders", default=gpio_input.ENCODERS_TEXT,
                    help="BCM pins A:B:push of encoders 1-4 (= knobs A-D), comma separated; "
                         "swap A and B of an encoder that counts the wrong way")
    ap.add_argument("--gpio-footswitch", type=int, default=gpio_input.FOOTSWITCH, help="BCM pin (0 = none)")
    ap.add_argument("--gpio-led", type=int, default=gpio_input.LED_PIN, help="BCM pin (0 = none)")
    ap.add_argument("--gpio-footswitch2", type=int, default=gpio_input.FOOTSWITCH2,
                    help="BCM pin of a second footswitch (scenes: press = next, hold = previous; V2: 7; 0 = none)")
    ap.add_argument("--gpio-led2", type=int, default=gpio_input.LED2_PIN, help="BCM pin of LED 2 (0 = none)")
    ap.add_argument("--mix-port", type=int, default=5603,
                    help="UDP port of melon-mix (crossfades, scene level, clip meter; 0 = don't use it)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show every mod-host command")
    args = ap.parse_args()
    for name, target in (("--turn-cc", TURN_CC), ("--press-cc", PRESS_CC)):
        nums = [int(x) for x in getattr(args, name[2:].replace("-", "_")).split(",")]
        if len(nums) != 4:
            raise SystemExit(f"{name} needs 4 numbers (A,B,C,D)")
        target[:] = nums
    global PRESS_LOW
    PRESS_LOW = not args.press_high
    knob_client = args.midi_port.rsplit(":", 1)[0].strip().lower()
    if knob_client and not knob_client.isdigit() and knob_client not in KNOB_CONTROLLERS:
        KNOB_CONTROLLERS.append(knob_client)

    plugins = families.prepare(catalog.scan(args.lv2_dir, args.match))   # grouped by family, clean names
    if not plugins:
        raise SystemExit(f"no LV2 plugins matching {args.match!r} found")

    if args.list:
        for p in plugins:
            print(f"[{families.FAMILY_LABEL.get(p.family, 'Other')}] {p.name}  <{p.uri}>  in={p.audio_in} out={p.audio_out}")
            for i, c in enumerate(p.controls):
                extra = f" [{', '.join(l for _, l in c.choices)}]" if c.choices else ""
                print(f"   {i + 1:>2}. {c.label:<22} {c.format(c.minimum)} .. {c.format(c.maximum)}"
                      f"  (default {c.format(c.default)}){extra}  {c.short_id}")
        return

    engine = FakeEngine() if args.fake else ModHost(port=args.port, verbose=args.verbose)
    pedal_ref = []              # the feedback thread starts before the Pedal exists
    try:
        engine.connect()
        if not args.fake:
            # mod-host only answers commands once a client is connected to its feedback port too,
            # so connect that first (and wait for it) before the first command.
            fb = Feedback(lambda *a: pedal_ref and pedal_ref[0].on_patch(*a),
                          lambda: engine.cmd("output_data_ready"),
                          port=args.feedback_port or args.port + 1, verbose=args.verbose)
            fb.start()
            t = time.time()
            while not fb.connected and time.time() - t < 10:
                time.sleep(0.05)
            if not fb.connected:
                print("! mod-host feedback port not connected yet; mod-host may not answer until it is")
        engine.clear()          # instances left by a previous run (a restart of only this controller)
    except (ModHostError, OSError) as e:
        raise SystemExit(f"mod-host does not answer: {e}")
    costs = CostTable(args.costs)
    meter = None if (args.fake or args.no_dsp_meter) else open_meter()

    display = Display(enabled=not args.no_lcd)
    lcd = display                        # the LCD alone (short notices the apps don't need as errors)
    hub = (RemoteHub(port=args.remote_port, bt_midi_path=None if args.fake else bt_midi.BT_PATH)
           if args.remote_port else None)
    if hub:
        display = hub.wrap(display)      # LCD updates also go to the apps
    store = PresetStore(args.presets)
    ports = audio_io.PortStore()
    saved_cap, saved_pb = ports.get(audio_io.card())
    capture = (args.capture.split(",") if args.capture else saved_cap
               or (os.environ.get("MELON_CAPTURE") or "system:capture_1").split(","))
    playback = (args.playback.split(",") if args.playback else saved_pb
                or (os.environ.get("MELON_PLAYBACK") or "system:playback_1,system:playback_2").split(","))
    print(f"Audio: {audio_io.card()} {audio_io.card_info()}  in {','.join(capture)}  out {','.join(playback)}")
    pedal = Pedal(engine, plugins, capture, playback, display, store, costs, meter,
                  split=SplitStore(SPLIT_PATH if not args.fake else None))
    pedal.hw = hardware.HardwareSettings(hardware.HARDWARE_PATH if not args.fake else None)
    pedal.midi_map = midi_map.MidiMap(midi_map.MIDI_PATH if not args.fake else None)
    display.set_flip(pedal.hw.flip)      # through the app wrapper too (an attribute set would stay on the wrapper)
    display.set_theme(pedal.hw.theme)
    display.set_shift(pedal.hw.shift)
    pedal.recorder = recorder.Recorder(folder=args.rec_dir or None,
                                       on_end=lambda msg: pedal.safely(pedal.rec_ended, msg))
    if args.rec_http_port and not args.fake:
        try:
            pedal.rec_server = rec_server.RecServer(pedal.recorder.current_folder, lambda: pedal.recorder.file,
                                                    port=args.rec_http_port).start()
            print(f"recordings: Wi-Fi download on port {args.rec_http_port}")
        except OSError as e:
            print(f"! recordings download off: {e}")
    if audio_io.card() == "none":
        print("! no audio interface: running silent (JACK dummy driver) until one is plugged in")
        display.notice("No audio interface - plug one in")
    pedal.ports = ports
    if args.mix_port and not args.fake:
        pedal.mixer = Mixer(port=args.mix_port)
        pedal.mixer.ping()
        pedal.mixer.on_change = pedal.mixer_changed
        watch = ClipWatch(pedal.mixer, pedal.on_clip, inputs_used=lambda: len(pedal.capture))

        def level_live(live):
            """Live levels: LCD header meter (during a check or when switched on) and the apps' Levels screen."""
            m = pedal.level_meter
            lcd.meter(live if live is not None and (m.check is not None or m.lcd) else None)
            if live is not None and hub and time.monotonic() < m.watch_until:
                hub.broadcast({"ev": "levels", **live})

        def level_result(r):
            lcd.meter(None)
            lcd.meter_result({"good": "IN OK", "hot": "IN HOT", "clip": "IN CLIP", "low": "IN LOW",
                              "very_low": "IN LOW", "none": "NO INPUT"}.get(r["verdict"], ""), r["verdict"] == "good")
            if hub:
                hub.broadcast({"ev": "level_check", **r})

        pedal.level_meter = level_meter.LevelMeter(pedal, on_live=level_live, on_result=level_result)
        watch.meter = pedal.level_meter
        watch.start()
    if hub:
        pedal.t3k = tone3000.Tone3000(pedal.libs, on_event=hub.broadcast)
    if pedal.input_dbu is not None:
        print(f"Melon NAM input calibration: interface level {pedal.input_dbu:+.1f} dBu (INPUT_DBU)")
    pedal_ref.append(pedal)
    if hub:
        try:
            hub.start(pedal)
        except OSError as e:
            print(f"! remote API off: {e}")
        if args.web_port:
            try:
                hub.web = web_server.WebServer(hub, web_auth.WebAuth(web_auth.WEB_PATH if not args.fake else None),
                                               port=args.web_port).start()
                hub.broadcast(hub.msg_web())
                print(f"web interface: http://{hub.web.info()['host']}:{hub.web.port}")
            except OSError as e:
                print(f"! web interface off: {e}")
    start = next((i for i, p in enumerate(plugins) if args.plugin.lower() in (p.uri + p.name).lower()), 0)
    print(f"Found {len(plugins)} plugins: " + ", ".join(p.name for p in plugins))
    print(f"{sum(1 for p in store.slots if p)} presets in {args.presets}")
    print(f"press: A = bypass, B = next page, C = block on/off, D = next plugin | "
          f"hold B = next block, hold C = save, hold D = presets   (press CCs A-D: {PRESS_CC})")
    keeper = StateKeeper(args.state, pedal) if args.state and not args.fake else None
    with pedal.lock:
        if args.preset and pedal.load_preset(args.preset - 1):
            pass
        elif args.plugin or not (keeper and pedal.restore(keeper.read())):
            pedal.load(start)
        if pedal.split.on:
            try:
                pedal.apply_split()
            except ChainError as e:
                pedal.notice(f"split output: {e}")
    if keeper:
        keeper.start()

    gpio = None
    if not (args.no_gpio or args.fake):
        try:
            gpio = gpio_input.GpioControls(pedal, gpio_input.parse_pins(args.gpio_encoders),
                                           args.gpio_footswitch, args.gpio_led, args.gpio_footswitch2, args.gpio_led2)
            pedal.gpio_ok = True
            print(f"GPIO: encoders {args.gpio_encoders}, footswitch {args.gpio_footswitch}, LED {args.gpio_led}"
                  + (f", footswitch 2 {args.gpio_footswitch2} ({pedal.hw.fs2})" if args.gpio_footswitch2 else ""))
            for k, m in enumerate(pedal.hw.knobs):
                if m != {"turn": k, "press": k, "reverse": False}:
                    print(f"  knob {k + 1}: turn = encoder {m['turn'] + 1}{' (reversed)' if m['reverse'] else ''}, "
                          f"press = encoder {m['press'] + 1}")
        except Exception as e:
            print(f"! GPIO controls off: {e!r} (--no-gpio hides this)")

    if not (args.no_gamepad or args.fake):
        gamepad.Gamepad(pedal).start()       # X-input game controller (8BitDo dongle), whenever plugged in

    def dsp_header():
        """Keep the LCD header's "DSP nn%" and CPU temperature live (sends only on a change of 1 or more)."""
        last_load = last_temp = None
        while True:
            time.sleep(1.0)
            with pedal.lock:
                pedal.saver_check()              # screen saver / panel off after the idle times
            if meter:
                v = round(meter.load())
                if last_load is None or abs(v - last_load) >= 1:
                    last_load = v
                    display.dsp_load(v)
            t = cpu_temp()
            if t is not None and (last_temp is None or abs(t - last_temp) >= 1):
                last_temp = t
                display.temp(t)
    threading.Thread(target=dsp_header, daemon=True, name="dsp-header").start()

    def ports_changed(ports, new, gone):
        """A MIDI controller came or went (USB plug, Bluetooth connect): LCD icon, notice, apps."""
        with pedal.lock:
            pedal.midi_ports = ports
            display.midi(bool(ports))
            for n in new:
                lcd.notice(f"MIDI: {n} connected")
            for n in gone:
                lcd.notice(f"MIDI: {n} disconnected")
        if hub:
            hub.midi_ports_changed()

    midi_in = midi_input.MidiInput(on_ports=ports_changed)
    pedal.midi_input = midi_in
    pedal.midi_out.select(pedal.hw.midi_out)
    try:
        source = ((None, line) for line in sys.stdin) if args.stdin else midi_in.lines()
        for src, line in pedal.midi_out.tee(source):    # sent on first, then acted on
            pedal.midi(line, src or "")
    except KeyboardInterrupt:
        print()
    except ModHostError as e:
        print(f"! {e}")
    finally:
        if pedal.rec_server:
            pedal.rec_server.stop()
        if hub and hub.web:
            hub.web.stop()
        if pedal.recorder and pedal.recorder.on:
            pedal.recorder.stop()            # finish the WAV file
        if gpio:
            gpio.close()
        display.stopped()
        midi_in.stop()
        pedal.midi_out.close()
        try:
            engine.unload()
        except Exception:
            pass
        print("bye")


if __name__ == "__main__":
    main()
