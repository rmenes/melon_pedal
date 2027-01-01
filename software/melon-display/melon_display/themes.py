"""Colour themes for the pedal's screen, one per melon in the Melon branding (E:\\ai-projects\\melon-branding).

Each theme fills the same design tokens (docs/lcd-gui-design.md §3). Watermelon is the original
design, token for token. The others are worked out from the melon's palette
(melon-branding/tools/palettes.json):

    ink              -> boot background; ground, surface and lines are darker / lighter steps of it
    accent_on_dark   -> the "lime" role: knob arcs, values, selection, preset number, chain chips
    text_on_dark     -> main text
    flesh            -> the logo's flesh colour

Status colours keep their meaning in every theme, so a glance means the same thing whatever the
melon: OK (in tune, level fine) stays green, WARN (edited, fine adjust, out of tune) stays amber,
BYPASS stays red. One exception: Blood Melon's accent is red itself, so its BYPASS bar turns white.

Add a melon: copy its palette entries into PALETTES (and build its boot animation, boot/README.md).
"""

DEFAULT = "watermelon"

# The palette fields the screen uses, copied from melon-branding/tools/palettes.json
PALETTES = {
    "watermelon":        {"name": "Watermelon",        "ink": "#1E3A2B", "accent": "#7FD68A", "text": "#F4FBE9",
                          "flesh": "#FF5D73", "rind": "#4CB35A"},
    "canary-melon":      {"name": "Canary Melon",      "ink": "#3A2E12", "accent": "#FFD84A", "text": "#FFF8E1",
                          "flesh": "#FFF4D2", "rind": "#F6C915"},
    "honeydew":          {"name": "Honeydew",          "ink": "#2C4A2E", "accent": "#B9E59A", "text": "#F3F8E2",
                          "flesh": "#C6EBA2", "rind": "#C9DE8E"},
    "cantaloupe":        {"name": "Cantaloupe",        "ink": "#3D2B1C", "accent": "#FFB36B", "text": "#FFF3E6",
                          "flesh": "#FF9E50", "rind": "#CDB78C"},
    "santa-claus-melon": {"name": "Santa Claus Melon", "ink": "#1F3320", "accent": "#E8D24A", "text": "#F8F5DC",
                          "flesh": "#F8F5DC", "rind": "#3F7D3A"},
    "charentais-melon":  {"name": "Charentais Melon",  "ink": "#2B3A26", "accent": "#FFA85A", "text": "#FBF3E4",
                          "flesh": "#FF8636", "rind": "#A9BA8F"},
    "blood-melon":       {"name": "Blood Melon",       "ink": "#111111", "accent": "#FF3B47", "text": "#FFFFFF",
                          "flesh": "#D8101E", "rind": "#111111"},
    "gothic-melon":      {"name": "Gothic Melon",      "ink": "#120B17", "accent": "#C38BEB", "text": "#EDE3F7",
                          "flesh": "#8A3DBA", "rind": "#1B1222"},
    "synthwave-melon":   {"name": "Synthwave Melon",   "ink": "#1A0B2E", "accent": "#2DE2E6", "text": "#FF6AD5",
                          "flesh": "#FF7AD9", "rind": "#2DE2E6"},
}

# Fixed status colours (same meaning in every theme)
OK, WARN, BYPASS_RED = "#A6E07A", "#FFB547", "#C8262B"

# Watermelon = the original tokens of the LCD design, unchanged
WATERMELON = {
    "GROUND": "#0D1610", "SURFACE": "#172A1F", "LINE": "#2E4A39", "RIND": "#1E3A2B",
    "CREAM": "#F3ECD6", "SAGE": "#93AC9A", "DIM": "#7A9582", "LIME": "#A6E07A",
    "IDLE": "#3E5C49", "RULE": "#21392B", "FLESH": "#FF7B8A",
    "HILITE": "#1F3A2A",     # GraphicEQ: background behind the bands on the knobs
    "TICK": "#5E7D69",       # scroll bar thumb, fine-adjust ruler ticks
    "ON_RIND": "#B9CDBE",    # secondary text on the boot background
    "ON_LIME": "#24412F",    # secondary text on a selected (accent) row
    "BYPASS": BYPASS_RED, "ON_BYPASS": "#FFFFFF",
    "OK": OK, "AMBER": WARN,
}

# Per-theme fixes after looking at the screens
OVERRIDES = {
    "blood-melon": {"BYPASS": "#F2F2F2", "ON_BYPASS": "#111111"},     # red accent: the bypass bar goes white
    # outrun look: deep purple night (ink_deep / band) for cards and lines, lavender labels; cyan accent, pink text
    "synthwave-melon": {"GROUND": "#0D0221", "SURFACE": "#1E0A3C", "LINE": "#3B1A6E", "RULE": "#27104D",
                        "IDLE": "#4B2B80", "HILITE": "#2B0F54", "TICK": "#6E4FA8", "SAGE": "#B9A3D9",
                        "DIM": "#9A84BD", "ON_LIME": "#0D3B3D"},
}


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(c):
    return "#" + "".join(f"{max(0, min(255, round(v))):02X}" for v in c)


def mix(a, b, t):
    """Colour between a (t = 0) and b (t = 1)."""
    a, b = _rgb(a), _rgb(b)
    return _hex(x + (y - x) * t for x, y in zip(a, b))


def derive(p):
    """Design tokens for a melon palette, following how the Watermelon tokens sit around its colours."""
    ink, acc, txt = p["ink"], p["accent"], p["text"]
    ground = mix(ink, "#000000", 0.55)
    # near-black inks (Blood, Gothic): lift the cards a little more so they still read as cards
    lum = sum(_rgb(ink)) / 3
    lift = 0.13 if lum < 30 else 0.09
    return {
        "GROUND": ground,
        "SURFACE": mix(ground, acc, lift),
        "LINE": mix(ground, acc, lift + 0.15),
        "RULE": mix(ground, acc, lift + 0.04),
        "IDLE": mix(ground, acc, lift + 0.22),
        "RIND": ink,
        "CREAM": txt,
        "SAGE": mix(mix(ground, txt, 0.62), acc, 0.18),
        "DIM": mix(mix(ground, txt, 0.50), acc, 0.15),
        "LIME": acc,
        "FLESH": p["flesh"],
        "HILITE": mix(ground, acc, lift + 0.06),
        "TICK": mix(ground, acc, 0.40),
        "ON_RIND": mix(ink, txt, 0.72),
        "ON_LIME": mix(acc, ground, 0.78),
        "BYPASS": BYPASS_RED, "ON_BYPASS": "#FFFFFF",
        "OK": OK, "AMBER": WARN,
    }


def tokens(key):
    """Design tokens for theme `key` (unknown names fall back to Watermelon)."""
    key = key if key in PALETTES else DEFAULT
    t = dict(WATERMELON) if key == DEFAULT else derive(PALETTES[key])
    t.update(OVERRIDES.get(key, {}))
    return t


def names():
    """[(key, display name)] in the order of the branding README."""
    return [(k, p["name"]) for k, p in PALETTES.items()]
