"""JACK buffer size per audio interface, chosen in the app (lower latency, docs/optimization-backlog.md).

Our default is 256 x 3 (5.3 ms per period at 48 kHz, ~16 ms through the pedal); Ardor runs 64 frames with
NAM on a Pi 4. The way to find what an interface and a chain can do: pick a smaller buffer, play, and watch the
timing stats (worst load, late callbacks) in the app.

The choice is written to /etc/melon-pedal/user.d/<card>.conf (PERIOD, NPERIODS), which melon-audio reads on
top of /etc/melon-pedal/audio.d/<card>.conf; the folder belongs to the pedal's user (install.sh). Applying it
restarts JACK (and with it mod-host and this controller): a few seconds of silence, then the same sound again
(state.py). The restart is allowed by the polkit rule install.sh adds.
"""
import os
import re
import subprocess

USER_DIR = "/etc/melon-pedal/user.d"
PERIODS = (32, 64, 128, 256, 512)
NPERIODS = (2, 3)


def current():
    """{"period", "nperiods", "rate"} JACK runs with now (from melon-audio's audio.env), values may be None."""
    def num(name):
        try:
            return int(os.environ.get(name, ""))
        except ValueError:
            return None
    return {"period": num("JACK_PERIOD"), "nperiods": num("JACK_NPERIODS"), "rate": num("JACK_RATE")}


def options():
    return {"periods": list(PERIODS), "nperiods": list(NPERIODS)}


def latency_ms(period, nperiods, rate=48000):
    """Round-trip buffering through JACK (input + output), roughly: (nperiods + 1) x period."""
    if not (period and nperiods and rate):
        return None
    return round((int(nperiods) + 1) * int(period) * 1000.0 / int(rate), 1)


def write(card, period, nperiods, folder=USER_DIR):
    """Save the buffer for `card`. Returns the file. Raises ValueError / OSError."""
    period, nperiods = int(period), int(nperiods)
    if period not in PERIODS or nperiods not in NPERIODS:
        raise ValueError(f"buffer must be one of {PERIODS} x {NPERIODS}")
    if not card or card in ("none", "default") or not re.fullmatch(r"[A-Za-z0-9_.-]+", card):
        raise ValueError("no audio interface to set the buffer for")
    path = os.path.join(folder, f"{card}.conf")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"# written by melon-pedald (app: Audio > Buffer)\nPERIOD={period}\nNPERIODS={nperiods}\n")
    os.replace(tmp, path)
    return path


def restart_jack():
    """Ask systemd to restart JACK (and the services bound to it). Returns an error text or ""."""
    try:
        r = subprocess.run(["systemctl", "restart", "--no-block", "melon-jack.service"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return "" if r.returncode == 0 else (r.stderr.strip() or f"systemctl failed ({r.returncode})")
