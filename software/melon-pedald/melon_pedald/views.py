"""Plugin-specific knob layouts: which controls a plugin shows right now, and in what order.

Most plugins get the default layout (all controls, 4 per page, in plugin order). Some plugins
publish controls that are only used in one of their modes; JUCE can't add or remove parameters
while running, so the host has to hide them:

Melon GraphicEQ publishes the bands of all three layouts (10, 31 and 7 "GE-7" bands, ids b10_*,
b31_*, b7_*) plus the GE-7 Level (level7). Only the bands of the chosen mode are shown, first,
then the plugin's settings (Bands mode, Precise, Output gain) on their own page:
    7 bands  -> 3 pages  (4 bands · 3 bands + Level · settings)
    10 bands -> 4 pages, 31 bands -> 9 pages
Hidden bands keep their values (and stay in presets), so switching modes loses nothing.
"""
import re

_BAND = re.compile(r"b(\d+)_(\d+)$")


def _chunk(controls):
    return [controls[i:i + 4] for i in range(0, len(controls), 4)]


def eq_band_count(plugin, values):
    """Bands in use by a Melon GraphicEQ-style plugin (7 / 10 / 31), or None for other plugins."""
    mode = plugin.control("mode")
    if mode is None or not mode.choices or not any(_BAND.match(c.short_id) for c in plugin.controls):
        return None
    v = values.get(mode.key, mode.default)
    label = min(mode.choices, key=lambda ch: abs(ch[0] - v))[1]
    m = re.match(r"\s*(\d+)", str(label))                 # "7 bands (GE-7)" -> 7
    return int(m.group(1)) if m else None


def _eq_parts(plugin, n):
    bands, extra, settings = [], [], []
    for c in plugin.controls:
        m = _BAND.match(c.short_id)
        if m:
            if int(m.group(1)) == n:
                bands.append((int(m.group(2)), c))
        elif c.short_id == "level7":
            if n == 7:
                extra.append(c)
        else:
            settings.append(c)
    return [c for _, c in sorted(bands, key=lambda t: t[0])], extra, settings


def pages(plugin, values):
    """Custom knob pages (lists of up to 4 controls), or None to use the default layout."""
    n = eq_band_count(plugin, values)
    if n is None:
        return None
    bands, extra, settings = _eq_parts(plugin, n)
    return _chunk(bands + extra) + _chunk(settings)


def bands(plugin, values):
    """The band controls to draw as a graph, or None to guess them from the controls."""
    n = eq_band_count(plugin, values)
    if n is None:
        return None
    return _eq_parts(plugin, n)[0]
