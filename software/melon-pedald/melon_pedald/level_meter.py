"""Level meter, input check and level match (melon-mix measures; this module judges).

The audio interface's input gain and the pedal's output level are set by hand, so the pedal helps:

- Live meter: input and output peaks (dBFS, 0 = the interface's maximum) and loudness (RMS), about 5 times
  a second, to the app's Levels screen and, while a check runs or the LCD meter is on, to the LCD header.
- Level check (10 s, "play your hardest"): judges the input against a target of -12 to -6 dBFS peaks and
  says how many dB to turn the interface's gain up or down; checks the output for clipping; and measures
  how much louder or quieter the sound is than the dry guitar (bypass), with the change of the preset's
  level that makes them match. Only the moments with playing count (input above GATE_DB).

The preset level (Pedal.level, saved in the preset) and the scene trim add up in melon-mix's master gain.
Readings come from mixer.ClipWatch every 0.1 s while wants() is true.
"""
import math
import time

TARGET = (-12.0, -6.0)          # good input peaks when playing hard (dBFS)
TARGET_MID = -9.0
CLIP_DB = -1.0                  # peaks from here on: clipping (or so close it will)
LOW_DB = -24.0                  # below: clearly too low
SILENT_DB = -60.0               # below: no signal
GATE_DB = -50.0                 # input RMS above this = playing (counts for the loudness match)
MIN_PLAYING = 2.0               # seconds of playing needed for the loudness match
CHECK_SECONDS = 10.0
STREAM_EVERY = 0.2              # live meter: at most 5 updates a second
WATCH_SECONDS = 120             # apps get live readings this long after asking (Levels screen open)
LEVEL_RANGE = (-24.0, 12.0)     # preset level (dB), same range as a scene trim


def db(x, floor=-120.0):
    """Amplitude (peak) -> dBFS."""
    return 20.0 * math.log10(x) if x > 0 else floor


def db_ms(ms, floor=-120.0):
    """Mean square -> dBFS (RMS)."""
    return 10.0 * math.log10(ms) if ms > 0 else floor


def judge_input(peak_db, nam_calibrated=False):
    """(verdict, message, dB to move the interface's gain) for the hardest-playing input peak."""
    if peak_db < SILENT_DB:
        return ("none", "No signal: is the guitar plugged into the interface's instrument input, "
                        "and is its gain turned up?", 0.0)
    adjust = round(TARGET_MID - peak_db)
    note = (" NAM captures are calibrated to this interface's level: after moving the gain, update "
            "INPUT_DBU (audio.d) or mark the knob position." if nam_calibrated else "")
    if peak_db >= CLIP_DB:
        return "clip", ("Clipping: turn the interface's input gain down at least 6 dB, then check again." + note), -6.0
    if peak_db > TARGET[1]:
        return "hot", f"A bit hot ({peak_db:.0f} dBFS peaks): turn the input gain down about {-adjust} dB." + note, adjust
    if peak_db >= TARGET[0]:
        return "good", f"Good input level ({peak_db:.0f} dBFS peaks).", 0.0
    if peak_db >= LOW_DB:
        return "low", f"A little low ({peak_db:.0f} dBFS peaks): turn the input gain up about {adjust} dB." + note, adjust
    return "very_low", f"Low ({peak_db:.0f} dBFS peaks): turn the input gain up about {adjust} dB." + note, adjust


class LevelMeter:
    def __init__(self, pedal, on_live=None, on_result=None):
        self.pedal = pedal
        self.on_live = on_live          # callback(dict) live reading (apps / LCD), throttled
        self.on_result = on_result      # callback(dict) when a check ends
        self.watch_until = 0.0          # apps watching (Levels screen open)
        self.lcd = False                # LCD header meter always on (app setting, not saved)
        self.check = None               # the running check (dict) or None
        self._fresh = True              # first reading after a pause: melon-mix's sums cover the pause, skip
        self._acc = None                # live: peaks since the last update
        self._last_sent = 0.0
        self._last_feed = None

    # ---------------------------------------------------------------- control
    def wants(self):
        on = self.check is not None or self.lcd or time.monotonic() < self.watch_until
        if not on:
            self._fresh = True
        return on

    def watch(self, on):
        self.watch_until = time.monotonic() + WATCH_SECONDS if on else 0.0

    def start_check(self, seconds=CHECK_SECONDS):
        seconds = min(max(float(seconds), 3.0), 30.0)
        self.check = {"until": time.monotonic() + seconds, "seconds": seconds, "in_peak": 0.0, "out_peak": 0.0,
                      "in_pow": 0.0, "out_pow": 0.0, "playing": 0.0, "bypassed": bool(self.pedal.bypassed),
                      "level": float(getattr(self.pedal, "level", 0.0))}
        print(f"level check: play your hardest for {seconds:.0f} s")

    def cancel_check(self):
        self.check = None
        self._stopped()

    def set_lcd(self, on):
        self.lcd = bool(on)
        if not self.lcd:
            self._stopped()

    def _stopped(self):
        """Nothing for the LCD any more (check cancelled / LCD meter off): on_live(None) takes it away."""
        if self.check is None and not self.lcd and self.on_live:
            self.on_live(None)

    # ---------------------------------------------------------------- readings
    def _inputs(self):
        return max(1, min(2, len(getattr(self.pedal, "capture", []) or [1])))

    def _outputs(self):
        """Output channels that carry the chain: Left only while the split (Right = + cab) is on."""
        return [0] if getattr(self.pedal, "split_block", None) is not None else [0, 1]

    def feed(self, peaks, levels, now=None):
        """One reading from ClipWatch: peaks {"in","out"} and mean squares {"in","out","frames"} (or None)."""
        now = time.monotonic() if now is None else now
        secs = min(max(now - self._last_feed, 0.0), 0.5) if self._last_feed is not None else 0.0
        self._last_feed = now
        if self._fresh:                 # sums since the last time nobody listened: not this moment
            self._fresh = False
            return
        n_in, outs = self._inputs(), self._outputs()
        in_pk = max(peaks["in"][:n_in])
        out_pk = max(peaks["out"][i] for i in outs)
        in_ms = out_ms = None
        if levels and levels.get("frames"):
            in_ms = sum(levels["in"][:n_in]) / n_in
            out_ms = sum(levels["out"][i] for i in outs) / len(outs)

        a = self._acc or {"in_peak": 0.0, "out_peak": 0.0, "in_ms": [], "out_ms": []}
        a["in_peak"], a["out_peak"] = max(a["in_peak"], in_pk), max(a["out_peak"], out_pk)
        if in_ms is not None:
            a["in_ms"].append(in_ms)
            a["out_ms"].append(out_ms)
        self._acc = a

        c = self.check
        if c is not None:
            c["in_peak"], c["out_peak"] = max(c["in_peak"], in_pk), max(c["out_peak"], out_pk)
            if in_ms is not None and db_ms(in_ms) > GATE_DB:
                c["in_pow"] += in_ms * secs
                c["out_pow"] += out_ms * secs
                c["playing"] += secs
            if now >= c["until"]:
                self.check = None
                self._finish(c)

        if now - self._last_sent >= STREAM_EVERY - 0.02:      # (readings come every ~0.1 s)
            self._last_sent = now
            self._acc = None
            live = {"in_peak": round(db(a["in_peak"]), 1), "out_peak": round(db(a["out_peak"]), 1),
                    "in_rms": round(db_ms(sum(a["in_ms"]) / len(a["in_ms"])), 1) if a["in_ms"] else None,
                    "out_rms": round(db_ms(sum(a["out_ms"]) / len(a["out_ms"])), 1) if a["out_ms"] else None,
                    "checking": round(max(0.0, c["until"] - now), 1) if self.check is not None else None}
            if self.on_live:
                self.on_live(live)

    def _finish(self, c):
        in_peak, out_peak = db(c["in_peak"]), db(c["out_peak"])
        verdict, msg, adjust = judge_input(in_peak, getattr(self.pedal, "input_dbu", None) is not None)
        r = {"in_peak": round(in_peak, 1), "out_peak": round(out_peak, 1), "verdict": verdict, "msg": msg,
             "adjust_db": adjust, "playing": round(c["playing"], 1), "level": round(c["level"], 1),
             "diff_db": None, "match_db": None, "out_msg": ""}
        if out_peak >= CLIP_DB and verdict != "none":
            r["out_msg"] = f"The output reaches {out_peak:.1f} dBFS: lower the preset level, or the chain's volume."
        if c["playing"] >= MIN_PLAYING and c["in_pow"] > 0 and c["out_pow"] > 0:
            diff = db_ms(c["out_pow"] / c["playing"]) - db_ms(c["in_pow"] / c["playing"])
            r["diff_db"] = round(diff, 1)
            if c["bypassed"]:
                r["match_msg"] = "The pedal was bypassed: switch the effect on to compare a preset with the dry guitar."
            else:
                lo, hi = LEVEL_RANGE
                want = min(max(c["level"] - diff, lo), hi)
                r["match_db"] = round(want, 1)
                if abs(diff) < 1.0:
                    r["match_msg"] = "This sound is as loud as the dry guitar."
                else:
                    r["match_msg"] = (f"This sound is {abs(diff):.1f} dB {'louder' if diff > 0 else 'quieter'} than "
                                      f"the dry guitar: preset level {c['level']:+.1f} -> {want:+.1f} dB matches it.")
        elif verdict != "none":
            r["match_msg"] = "Not enough playing to compare the loudness: play for the whole check."
        print(f"level check: in {r['in_peak']} dBFS ({verdict}), out {r['out_peak']} dBFS, "
              f"vs dry {r['diff_db']} dB, playing {r['playing']} s")
        if self.on_result:
            self.on_result(r)

