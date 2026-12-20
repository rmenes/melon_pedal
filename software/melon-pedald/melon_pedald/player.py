"""Melon Player block (software/melon-player, an LV2 plugin): plays one of the recorder's takes once or in
a loop on top of the guitar, as a block of the chain, with knobs like any effect:

    Play (on / off)   Mode (Once / Loop)   Take (a file of the Recordings library, like a NAM model)   Level (dB)

The plugin reports "playing" (a control output port, mod-host monitor_output -> feedback "output_set"), so a
one-shot that reaches its end turns Play off again here and the next press plays it from the top.

This module holds what the pedal needs around it: which block / control is which, Play never saved "on" in
presets or the last-sound state (a preset never starts a take by itself) and the play state shown in the LCD
header and the app (PlayState).
"""
import os
import time

SLUG = "player"                 # chain.py: URI ".../melon-player" -> "player"
PLAY, MODE, TAKE, LEVEL = "play", "mode", "take_index", "level"
OUTPUT = "playing"              # control output port the pedal watches (mod-host monitor_output)
MODES = ("once", "loop")


def _slug(uri):
    from .chain import _slug as s
    return s(uri)


def is_player(plugin):
    return plugin is not None and _slug(plugin.uri) == SLUG


def is_transport(plugin, control):
    """Play: a performance switch, not a sound setting (not saved on, not part of scenes or EDITED)."""
    return control is not None and control.short_id == PLAY and is_player(plugin)


def mode_of(block):
    c = block.plugin.control(MODE)
    return "loop" if c is None or block.values.get(c.key, 1.0) >= 0.5 else "once"


def take_seconds(path):
    """Length of a WAV take (None if it can't be read)."""
    if not path or not os.path.isfile(path):
        return None
    try:
        from .rec_server import take_info
        return take_info(path)["seconds"]
    except OSError:
        return None


class PlayState:
    """What the LCD header and the app show: the first Player block of the chain, playing or not."""

    def __init__(self):
        self.playing = False
        self.play_mode = None
        self.since = None           # time.monotonic() at the start
        self.seconds = None         # length of the take (None = unknown)

    def start(self, mode, seconds):
        self.playing, self.play_mode, self.since, self.seconds = True, mode, time.monotonic(), seconds

    def stop(self):
        self.playing, self.since = False, None

    def position(self):
        if not self.playing or self.since is None:
            return 0.0
        t = time.monotonic() - self.since
        if self.seconds:
            t = t % self.seconds if self.play_mode == "loop" else min(t, self.seconds)
        return t
