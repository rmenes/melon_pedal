"""Screen protection for the LCD (image retention): the screen saver picture and the pixel shift.

melon-pedald decides when (idle times in its hardware settings, set from the app) and sends op "saver":
  "saver" -> this picture: a half slice drifting slowly over black, changing melon now and then, so no pixel
             holds one colour for long
  "off"   -> the panel is switched off (ST7789 display off + sleep; the backlight is wired to power, so it
             can't go dark, but the panel stops holding a picture)
  None    -> back to normal
The pixel shift moves every normal screen by up to one pixel every few minutes (st "shift", default on).
"""
import math
import time

from PIL import Image

from . import gamekit as kit, themes, ui

W, H = ui.W, ui.H
SHIFT_EVERY = 180                       # seconds between pixel shifts
SHIFTS = [(0, 0), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
SPEED = (11.0, 7.0)                     # px/s of the drifting slice
MELON_EVERY = 40                        # seconds before the slice turns into the next melon
SAVER_FPS = 5


def shift_step(now=None):
    return int((time.monotonic() if now is None else now) // SHIFT_EVERY) % len(SHIFTS)


def shifted(img, step, bg):
    """img moved by SHIFTS[step] pixels (the edge it uncovers gets the background colour)."""
    dx, dy = SHIFTS[step]
    if not dx and not dy:
        return img
    out = Image.new("RGB", img.size, bg)
    out.paste(img, (dx, dy))
    return out


def _bounce(t, span):
    """Triangle wave 0..span..0."""
    if span <= 0:
        return 0.0
    p = t % (2 * span)
    return p if p < span else 2 * span - p


class Saver:
    def __init__(self):
        self.t0 = time.monotonic()
        self.sprites = {}

    def sprite(self, key):
        sp = self.sprites.get(key)
        if sp is None:
            saved = ui.THEME
            ui.apply_theme(key)                 # the melon's own colours for its slice
            col = kit.Colors(key)
            ui.apply_theme(saved)
            sp = self.sprites[key] = kit.half_slice(col, 54, 25, seeds=3)
        return sp

    def frame(self, now=None):
        t = (time.monotonic() if now is None else now) - self.t0
        keys = [ui.THEME] + [k for k in themes.PALETTES if k != ui.THEME]
        key = keys[int(t // MELON_EVERY) % len(keys)]
        sp = self.sprite(key)
        img = Image.new("RGB", (W, H), "#000000")
        x = _bounce(t * SPEED[0], W - sp.width)
        y = _bounce(t * SPEED[1] + 37, H - sp.height)
        img.paste(sp, (int(x), int(y)), sp)
        return img

    @staticmethod
    def fps_wait(now=None):
        el = (time.monotonic() if now is None else now)
        return 1 / SAVER_FPS - (el % (1 / SAVER_FPS)) + 0.001
