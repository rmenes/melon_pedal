"""Shared pieces of the pedal's games (Tempest, Kaboom, Snake; Breakout has its own copies).

Every game has the same interface, used by Screen (__main__.py):
    turn(d=None, abs=None)   knob turned: d = encoder clicks (+ = clockwise), abs = NexFoot knob position 0..1
    press(k)                 knob 2-4 pressed (knob 1 = quit, handled by melon-pedald)
    update(now)              move the game on (called every frame)
    frame(st)                the 320x240 picture (st = the controller's state: bypass for the header)
"""
import json
import math
import os
import time

from PIL import Image, ImageDraw

from . import themes, ui
from .breakout import Colors   # noqa: F401  (the theme's game colours: rind, band, flesh, seed, ...)

W, H, S = ui.W, ui.H, ui.S
HUD_H = 22
SCORES_DIR = os.path.expanduser("~/.config/melon-display")


def load_best(name):
    try:
        with open(os.path.join(SCORES_DIR, f"{name}.json")) as f:
            return int(json.load(f).get("best", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


def save_best(name, n):
    try:
        os.makedirs(SCORES_DIR, exist_ok=True)
        with open(os.path.join(SCORES_DIR, f"{name}.json"), "w") as f:
            json.dump({"best": int(n)}, f)
    except OSError as e:
        print(f"! could not save the {name} best score ({e})", flush=True)


class Knob:
    """Turns either kind of knob into clicks: GPIO encoders send clicks, NexFoot knobs send positions."""

    def __init__(self, step=0.05):
        self.step = step          # NexFoot: this much travel (0..1) = one click
        self.last = None
        self.rest = 0.0

    def clicks(self, d=None, abs=None):
        if abs is None:
            return int(d or 0)
        a = float(abs)
        if self.last is None:
            self.last = a
            return 0
        self.rest += (a - self.last) / self.step
        self.last = a
        n = int(self.rest)
        self.rest -= n
        return n


class Clock:
    """dt between frames, capped so a slow frame never makes things jump."""

    def __init__(self, cap=0.05):
        self.cap, self.last = cap, None

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        dt = 0.0 if self.last is None else max(0.0, min(self.cap, now - self.last))
        self.last = now
        return dt

    def reset(self):
        self.last = None


def header(c, col, score, lives, label, bypass=False, flash="", life_icon=True):
    """Top bar like Breakout's: SCORE left, label (or BYPASS / a flash) in the middle, lives as slices right."""
    c.rect(0, HUD_H, W, 1, fill=col.line)
    fl, fv = ui.font("barlow", 600, 11), ui.font("barlow", 700, 15)
    c.text(8, 15, "SCORE", fl, col.sage)
    c.text(8 + c.textw("SCORE ", fl), 15.5, f"{score}", fv, col.cream)
    if bypass:
        fb = ui.font("barlow", 700, 11)
        pw = c.textw("BYPASS", fb) + 12
        c.rect(W / 2 - pw / 2, 4, pw, 15, fill=col.bypass, r=4)
        c.center(W / 2, 11.5, "BYPASS", fb, col.on_bypass)
    else:
        c.center(W / 2, 11.5, flash or label, fl, col.amber if flash else col.sage)
    if life_icon:
        for i in range(lives):
            x = W - 14 - i * 17
            c.d.pieslice([(x - 7) * S, 0, (x + 7) * S, 14 * S], 0, 180, fill=col.rind)
            c.d.pieslice([(x - 5) * S, 2 * S, (x + 5) * S, 12 * S], 0, 180, fill=col.flesh)


def overlay(col, lines, cy=140):
    """Message panel in the middle of the screen. lines = [(text, "title"|"sub"|"hint")]. RGBA."""
    im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sizes = {"title": ("fredoka", 600, 24), "sub": ("barlow", 600, 14), "hint": ("barlow", 600, 12)}
    colors = {"title": col.accent, "sub": col.cream, "hint": col.sage}
    gaps = {"title": 30, "sub": 22, "hint": 20}

    def fitted(t, k):                   # a line too wide for the screen gets a smaller font
        fam, wt, px = sizes[k]
        f = ui.font(fam, wt, px)
        while px > 9 and d.textlength(t, font=f) / S > W - 40:
            px -= 1
            f = ui.font(fam, wt, px)
        return f
    fonts = [fitted(t, k) for t, k in lines]
    total = sum(gaps[k] for _, k in lines)
    width = min(W - 12, max(d.textlength(t, font=f) for (t, _), f in zip(lines, fonts)) / S + 28)
    y0 = cy - total / 2
    r, g, b = themes._rgb(col.ground)
    d.rounded_rectangle([(W / 2 - width / 2) * S, (y0 - 8) * S, (W / 2 + width / 2) * S, (y0 + total + 4) * S],
                        radius=10 * S, fill=(r, g, b, 228), outline=col.line, width=S)
    y = y0
    for (t, k), f in zip(lines, fonts):
        y += gaps[k]
        d.text((W / 2 * S, (y - 6) * S), t, font=f, fill=colors[k], anchor="ms")
    return im.reduce(S)


def sprite(w, h, draw):
    """RGBA sprite w x h, drawn anti-aliased: draw(ImageDraw, S) works in 2x pixels."""
    im = Image.new("RGBA", (max(1, int(w * S)), max(1, int(h * S))), (0, 0, 0, 0))
    draw(ImageDraw.Draw(im), S)
    return im.reduce(S)


def half_slice(col, w, h, seeds=3):
    """The mascot's half slice, flat side up: rind, band, flesh, seeds."""
    def draw(d, s):
        ww, hh = w * s, h * s

        def half(inset, color):
            d.pieslice([inset, -hh + inset, ww - inset, hh - inset], 0, 180, fill=color)
        half(0, col.rind)
        half(hh * 0.17, col.band)
        half(hh * 0.30, col.flesh)
        for i in range(seeds):
            fx = (i + 1) / (seeds + 1)
            fy = 0.3 if i % 2 == 0 else 0.5
            sx, sy = ww * fx, hh * fy
            d.ellipse([sx - s * 1.1, sy - s * 1.6, sx + s * 1.1, sy + s * 1.6], fill=col.seed)
    return sprite(w, h, draw)


def whole_melon(col, r, face=False, angry=False):
    """A round watermelon (rind with stripes), optionally with a face (Kaboom's Mad Melon)."""
    size = 2 * r + 2

    def draw(d, s):
        c = size * s / 2
        R = r * s
        d.ellipse([c - R, c - R, c + R, c + R], fill=col.rind)
        stripe = themes.mix(col.rind, col.ground, 0.45)
        for k in (-0.55, 0.0, 0.55):                    # curved stripes
            d.arc([c - R * (0.35 + abs(k) * 0.6) + k * R * 0.5, c - R, c + R * (0.35 + abs(k) * 0.6) + k * R * 0.5,
                   c + R], 250, 290, fill=stripe, width=max(1, int(R * 0.16)))
            d.line([c + k * R * 0.9, c - R * 0.92, c + k * R * 0.75, c + R * 0.92], fill=stripe,
                   width=max(1, int(R * 0.13)))
        d.ellipse([c - R * 0.12, c - R * 1.08, c + R * 0.12, c - R * 0.86], fill=col.band)   # stem
        if face:
            ey = c - R * 0.12
            for ex in (c - R * 0.38, c + R * 0.38):
                d.ellipse([ex - R * 0.2, ey - R * 0.22, ex + R * 0.2, ey + R * 0.22], fill=col.cream)
                d.ellipse([ex - R * 0.08, ey - R * 0.06, ex + R * 0.1, ey + R * 0.14], fill=col.ground)
            if angry:                                  # brows
                d.line([c - R * 0.62, ey - R * 0.42, c - R * 0.2, ey - R * 0.24], fill=col.ground, width=int(R * 0.12))
                d.line([c + R * 0.62, ey - R * 0.42, c + R * 0.2, ey - R * 0.24], fill=col.ground, width=int(R * 0.12))
            d.chord([c - R * 0.42, c + R * 0.05, c + R * 0.42, c + R * 0.62], 0, 180, fill=col.flesh)
    return sprite(size, size, draw)


def seed(color, w, h, outline=None):
    """A melon seed: a teardrop, point up."""
    def draw(d, s):
        ww, hh = w * s, h * s
        d.ellipse([0, hh * 0.25, ww, hh], fill=color, outline=outline, width=s if outline else 0)
        d.polygon([(ww * 0.18, hh * 0.5), (ww / 2, 0), (ww * 0.82, hh * 0.5)], fill=color)
    return sprite(w, h, draw)


def paste(img, sp, cx, cy):
    img.paste(sp, (int(round(cx - sp.width / 2)), int(round(cy - sp.height / 2))), sp)


def rotated(sp, degrees):
    """Sprite turned (counter-clockwise, PIL style), anti-aliased."""
    big = sp.resize((sp.width * 2, sp.height * 2), Image.BICUBIC)
    return big.rotate(degrees, resample=Image.BICUBIC, expand=True).reduce(2)


def lerp(a, b, t):
    return a + (b - a) * t


def dist(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)
