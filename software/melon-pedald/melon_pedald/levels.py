"""Gain staging of Melon NAM blocks, set by the pedal (TONE3000 DIY pedal ideas, docs/optimization-backlog.md).

Melon NAM has three controls the pedal manages itself (melon_plugins: plugins/Nam/Source/NamLevels.h):
- Input Calibration (in_cal) + Interface Level (in_dbu): a capture with calibration data gets
  "interface level - the capture's input_level_dbu" dB more input, so it reacts like the real gear.
  The interface level is INPUT_DBU in the interface's audio.d/<card>.conf (dBu at the jack for 0 dBFS),
  which melon-audio passes on as MELON_INPUT_DBU. Unknown: calibration off (unity, as before).
- Calibrated Out (handoff): on for a NAM block that feeds a later NAM block (drive capture into amp capture),
  so the second capture is pushed as hard as the real pedal pushed the real amp.

These controls are hidden from the knob pages and don't count as an edit of a preset.
"""
import os

from .chain import _slug

MANAGED = ("in_cal", "in_dbu", "handoff")      # Melon NAM controls the pedal sets (short ids)
DEFAULT_DBU = 12.0                              # NeuralAudio's default interface level


def interface_dbu(env=None):
    """The interface's input level for 0 dBFS (dBu), or None when it isn't known."""
    text = (os.environ if env is None else env).get("MELON_INPUT_DBU", "").strip()
    try:
        return float(text) if text else None
    except ValueError:
        print(f"! MELON_INPUT_DBU={text!r} is not a number: NAM input calibration off")
        return None


def is_nam(block):
    return _slug(block.plugin.uri) == "nam"


def managed(plugin, control):
    """True for a control of `plugin` the pedal sets itself (Melon NAM gain staging)."""
    return control is not None and control.short_id in MANAGED and _slug(plugin.uri) == "nam"


def targets(chain, dbu):
    """{block index: {short_id: value}} for the NAM blocks of a chain (only controls the plugin has)."""
    out = {}
    nam = [i for i, b in enumerate(chain) if is_nam(b)]
    for i in nam:
        b = chain[i]
        want = {"in_cal": 1.0 if dbu is not None else 0.0,
                "in_dbu": float(dbu if dbu is not None else DEFAULT_DBU),
                "handoff": 1.0 if any(j > i for j in nam) else 0.0}
        have = {sid: v for sid, v in want.items() if b.plugin.control(sid) is not None}
        if have:
            out[i] = have
    return out
