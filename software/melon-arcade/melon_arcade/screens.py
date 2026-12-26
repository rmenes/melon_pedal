"""The arcade's screens in the Melon design (fonts, theme colours and slices from melon-display):
launcher (tabs Recent / NES / SNES / Genesis / Doom, game list), loading, the in-game menu and messages.
Everything is drawn at 320x240 like the pedal's own screens.
"""
from PIL import Image

from melon_display import gamekit as kit
from melon_display import ui as mui

W, H = mui.W, mui.H
ROW_H, VISIBLE, LIST_Y = 27, 6, 52


def _theme(key):
    mui.apply_theme(key)
    return kit.Colors(mui.THEME)


def header(c, pad_name, right=""):
    c.text(8, 16, "MELON ARCADE", mui.font("fredoka", 600, 15), mui.LIME)
    f = mui.font("barlow", 600, 12)
    x = W - 8
    s = "PAD" if pad_name else "NO PAD"
    c.text(x, 15, s, f, mui.SAGE if pad_name else mui.AMBER, anchor="rs")
    x -= c.textw(s, f) + 3
    c.circle(x - 2.5, 11, 2.5, fill=mui.OK if pad_name else mui.IDLE)
    if right:
        c.text(x - 14, 15, right, f, mui.SAGE, anchor="rs")
    c.rect(0, 22, W, 1, fill=mui.RULE)


def tabs(c, items, sel):
    f = mui.font("barlow", 700, 12)
    x = 8
    for i, (label, count) in enumerate(items):
        s = f"{label} {count}" if count is not None else label
        w = c.textw(s, f) + 16
        on = i == sel
        c.rect(x, 28, w, 18, fill=mui.LIME if on else mui.SURFACE, r=9)
        c.center(x + w / 2, 37, s, f, mui.GROUND if on else mui.SAGE)
        x += w + 6


def launcher(theme, pad_name, tab_items, tab, rows, sel, empty=None, recent=False):
    """rows: [(name, meta, resume)]; empty: (title, line1, line2) when the list is empty."""
    col = _theme(theme)
    c = mui.Canvas(bg=mui.GROUND)
    header(c, pad_name)
    tabs(c, tab_items, tab)
    if not rows:
        sp = kit.half_slice(col, 70, 32, seeds=3)
        c.im.paste(sp.resize((sp.width * 2, sp.height * 2), Image.LANCZOS), ((W - sp.width) * 2 // 2 * 1, 64 * 2),
                   sp.resize((sp.width * 2, sp.height * 2), Image.LANCZOS))
        t, l1, l2 = empty or ("No games", "", "")
        c.center(W / 2, 128, t, mui.font("fredoka", 600, 19), mui.CREAM)
        c.center(W / 2, 152, l1, mui.font("barlow", 600, 13), mui.SAGE)
        c.center(W / 2, 170, l2, mui.font("barlow", 600, 13), mui.SAGE)
        mui.footer(c, [["B", "quit"], ["R", "next system", True]])
        return c.image()
    start = max(0, min(sel - 2, len(rows) - VISIBLE))
    fname, fm, fn = mui.font("fredoka", 500, 16), mui.font("barlow", 700, 11), mui.font("barlow", 700, 13)
    x, rw = 6, W - 6 - 13
    for i, (name, meta, resume) in enumerate(rows[start:start + VISIBLE]):
        y = LIST_Y + i * ROW_H
        on = start + i == sel
        if on:
            c.rect(x, y, rw, ROW_H - 2, fill=mui.LIME, r=6)
        sub = mui.ON_LIME if on else mui.SAGE
        c.text(x + 8, y + 17.5, f"{start + i + 1:02d}", fn, sub)
        right = x + rw - 8
        if resume:                                   # a game left in the middle: picks up there
            s = "RESUME"
            w = c.textw(s, fm) + 10
            c.rect(right - w, y + 6, w, 14, fill=mui.GROUND if on else mui.SURFACE, r=7)
            c.center(right - w / 2, y + 13, s, fm, mui.LIME if on else mui.AMBER)
            right -= w + 6
        if meta:
            c.text(right, y + 17, meta, fm, sub, anchor="rs")
            right -= c.textw(meta, fm) + 8
        c.text(x + 34, y + 18, c.fit(name, fname, right - (x + 34)), fname, mui.GROUND if on else mui.CREAM)
    if len(rows) > VISIBLE:
        top, hgt = LIST_Y, VISIBLE * ROW_H - 2
        c.rect(W - 9, top, 3, hgt, fill=mui.RULE, r=1.5)
        th = hgt * VISIBLE / len(rows)
        c.rect(W - 9, top + (hgt - th) * start / (len(rows) - VISIBLE), 3, th, fill=mui.TICK, r=1.5)
    mui.footer(c, [["A", "play"], ["X", "start over"], ["B", "quit"]])
    return c.image()


def message(theme, title, line="", sub=""):
    _theme(theme)
    col = kit.Colors(mui.THEME)
    c = mui.Canvas(bg=mui.GROUND)
    sp = kit.half_slice(col, 70, 32, seeds=3)
    c.im.paste(sp.resize((sp.width * 2, sp.height * 2), Image.LANCZOS), ((W - sp.width), 70 * 2),
               sp.resize((sp.width * 2, sp.height * 2), Image.LANCZOS))
    c.center(W / 2, 140, c.fit(title, mui.font("fredoka", 600, 20), W - 30), mui.font("fredoka", 600, 20), mui.CREAM)
    if line:
        c.center(W / 2, 164, c.fit(line, mui.font("barlow", 600, 13), W - 30), mui.font("barlow", 600, 13), mui.SAGE)
    if sub:
        c.center(W / 2, 182, c.fit(sub, mui.font("barlow", 600, 12), W - 30), mui.font("barlow", 600, 12), mui.DIM)
    return c.image()


MENU = ["Resume", "Save state", "Load state", "Reset game", "Volume", "Quit to games"]


def game_menu(theme, game_img, title, sel, volume, has_state, note=""):
    """In-game menu over the darkened game picture."""
    _theme(theme)
    bg = Image.blend(game_img.convert("RGB"), Image.new("RGB", game_img.size, mui.GROUND), 0.72)
    c = mui.Canvas(bg=mui.GROUND)
    c.im.paste(bg.resize((W * 2, H * 2), Image.NEAREST), (0, 0))
    pw, ph = 228, 30 + len(MENU) * 25 + 12
    px, py = (W - pw) / 2, (H - ph) / 2
    c.rect(px, py, pw, ph, fill=mui.SURFACE, r=10, outline=mui.LINE, width=1)
    ft = mui.font("fredoka", 600, 15)
    c.center(W / 2, py + 17, c.fit(title, ft, pw - 20), ft, mui.LIME)
    f = mui.font("barlow", 600, 14)
    for i, item in enumerate(MENU):
        y = py + 32 + i * 25
        on = i == sel
        if on:
            c.rect(px + 8, y, pw - 16, 22, fill=mui.LIME, r=6)
        dim = item == "Load state" and not has_state
        fg = mui.GROUND if on else (mui.DIM if dim else mui.CREAM)
        label = item
        if item == "Volume":
            label = f"Volume   ◀ {int(round(volume * 100))}% ▶"
        c.text(px + 18, y + 15.5, label, f, fg)
    if note:
        fn = mui.font("barlow", 700, 12)
        w = c.textw(note, fn) + 14
        c.rect(W / 2 - w / 2, py + ph + 6, w, 17, fill=mui.AMBER, r=8)
        c.center(W / 2, py + ph + 14.5, note, fn, mui.GROUND)
    return c.image()
