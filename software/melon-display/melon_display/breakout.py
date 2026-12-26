"""Melon Breakout: a breakout game on the pedal's screen, in the Melon branding.

Bricks are melon parts in the colours of the screen theme: rind (two hits), band and flesh with
seeds; the paddle is the half slice of the mascot and the ball a seed. Now and then a broken flesh
brick drops a little slice: catch it for an extra life.

Started from the pedal's browser (Games tab) or the app. melon-pedald forwards the knobs here
(op "game", see Screen.apply); the audio never waits for the game, and the footswitch keeps working
(tap = bypass, shown in the header; hold = tuner, which ends the game).

Controls:  turn any knob  = move the paddle (GPIO encoders: clicks; NexFoot: knob position)
           press 2, 3 or 4 = launch · pause / resume · play again
           press 1         = quit (handled by melon-pedald)

Drawing: the field (bricks + header) is drawn anti-aliased only when it changes; each frame
pastes the paddle, the ball and the falling slices on a copy of it.
"""
import json
import math
import os
import random
import time

from PIL import Image, ImageDraw

from . import themes, ui

W, H, S = ui.W, ui.H, ui.S
HUD_H = 22
COLS, BRICK_W, BRICK_H, GAP_X, GAP_Y = 8, 35, 12, 4, 4
LEFT = (W - (COLS * BRICK_W + (COLS - 1) * GAP_X)) // 2
TOP = 40
PADDLE_W, PADDLE_H, PADDLE_Y = 52, 12, 222      # PADDLE_Y = flat top of the slice
BALL_R = 3.5
LIVES, MAX_LIVES = 3, 5
BASE_SPEED, LEVEL_SPEED, MAX_BOOST = 150.0, 14.0, 1.35   # px/s
CLICK_PX = 7                                      # paddle move per encoder click (before acceleration)
DROP_CHANCE, DROP_SPEED = 0.12, 70.0
POINTS = {"F": 10, "B": 20, "R": 30}
BEST_PATH = os.path.expanduser("~/.config/melon-display/breakout.json")

# R = rind (two hits), B = band, F = flesh, . = empty. They repeat faster after the last one.
LEVELS = [
    ("Fresh Cut", ["RRRRRRRR", "BBBBBBBB", "FFFFFFFF", "FFFFFFFF", "FFFFFFFF"]),
    ("The Slice", ["FFFFFFFF", "FFFFFFFF", ".FFFFFF.", ".BBBBBB.", "..RRRR.."]),
    ("Seed Party", ["RBRBRBRB", "FFFFFFFF", "F.F.F.F.", ".F.F.F.F", "BBBBBBBB", "RRRRRRRR"]),
    ("Rind Fortress", ["RRRRRRRR", "R.FFFF.R", "R.FBBF.R", "R.FFFF.R", "RRRRRRRR"]),
]


def load_best():
    try:
        with open(BEST_PATH) as f:
            return int(json.load(f).get("best", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


def save_best(n):
    try:
        os.makedirs(os.path.dirname(BEST_PATH), exist_ok=True)
        with open(BEST_PATH, "w") as f:
            json.dump({"best": int(n)}, f)
    except OSError as e:
        print(f"! could not save the Breakout best score ({e})", flush=True)


def _lum(h):
    r, g, b = themes._rgb(h)
    return (r + g + b) / 3


class Colors:
    """Game colours from the screen theme (ui tokens + the melon's palette)."""

    def __init__(self, key):
        p = themes.PALETTES.get(key) or themes.PALETTES[themes.DEFAULT]
        self.key = key
        self.ground, self.cream, self.sage, self.line = ui.GROUND, ui.CREAM, ui.SAGE, ui.LINE
        self.accent, self.amber, self.bypass, self.on_bypass = ui.LIME, ui.AMBER, ui.BYPASS, ui.ON_BYPASS
        rind = p["rind"] if _lum(p["rind"]) > 45 else p["accent"]     # near-black rinds (Blood, Gothic): accent
        self.rind = rind
        self.rind_cracked = themes.mix(rind, ui.GROUND, 0.45)
        self.band = themes.mix(p["text"], rind, 0.22)
        self.flesh = p["flesh"]
        self.seed = themes.mix(p["flesh"], "#000000", 0.7)
        self.ball = p["text"]


class Game:
    PAD_RATE = 34                       # game controller: paddle clicks per second at full tilt

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.best = load_best()
        self.colors = None
        self.sprites = {}
        self.field = None                 # cached anti-aliased field (bricks + header)
        self.field_key = None
        self.overlay = None
        self.overlay_key = None
        self.paddle_x = W / 2
        self.target_x = None              # NexFoot (absolute knobs): where the paddle goes
        self.last = None
        self.new_game()

    # ---------------------------------------------------------------- state
    def new_game(self):
        self.score, self.lives, self.level = 0, LIVES, 0
        self.new_best = False
        self.load_level()

    def load_level(self):
        name, rows = LEVELS[self.level % len(LEVELS)]
        self.level_name = name
        self.bricks = {}                  # (row, col) -> [kind, hits left]
        for r, line in enumerate(rows):
            for c, ch in enumerate(line):
                if ch in POINTS:
                    self.bricks[(r, c)] = [ch, 2 if ch == "R" else 1]
        self.drops = []                   # falling slices: [x, y]
        self.boost = 1.0
        self.ready("level")

    def ready(self, why):
        """Ball on the paddle, waiting for a press. why: level (new level) | life (ball lost)."""
        self.state, self.why = "ready", why
        self.bx, self.by = self.paddle_x, PADDLE_Y - BALL_R - 0.5
        self.vx = self.vy = 0.0
        self.flash, self.flash_until = "", 0.0
        self.changed()

    @property
    def speed(self):
        return (BASE_SPEED + LEVEL_SPEED * self.level) * self.boost

    def launch(self):
        a = math.radians(self.rng.uniform(-30, 30))
        self.vx, self.vy = self.speed * math.sin(a), -self.speed * math.cos(a)
        self.state = "play"
        self.overlay_key = None

    def changed(self):
        self.field_key = None
        self.overlay_key = None

    # ---------------------------------------------------------------- input
    def turn(self, d=None, abs=None):
        if abs is not None:
            self.target_x = PADDLE_W / 2 + max(0.0, min(1.0, float(abs))) * (W - PADDLE_W)
        elif d:
            self.target_x = None
            self.paddle_x = self._clamp_paddle(self.paddle_x + float(d) * CLICK_PX)

    def press(self, k=3):
        if self.state == "ready":
            self.launch()
        elif self.state == "play":
            self.state = "paused"
        elif self.state == "paused":
            self.state = "play"
            self.last = None
        elif self.state == "over":
            self.new_game()
        self.overlay_key = None

    @staticmethod
    def _clamp_paddle(x):
        return max(PADDLE_W / 2, min(W - PADDLE_W / 2, x))

    # ---------------------------------------------------------------- physics
    def update(self, now=None):
        now = time.monotonic() if now is None else now
        dt = 0.0 if self.last is None else min(0.05, now - self.last)
        self.last = now
        if self.target_x is not None:                    # glide to the absolute knob position
            self.paddle_x = self._clamp_paddle(self.paddle_x + (self.target_x - self.paddle_x) * min(1.0, dt * 18))
        if self.state == "ready":
            self.bx = self.paddle_x
            return
        if self.state != "play" or dt <= 0:
            return
        self._drops(dt)
        steps = max(1, int(math.ceil(self.speed * dt / 2.5)))
        for _ in range(steps):
            if self._step(dt / steps):
                break

    def _step(self, dt):
        """Move the ball a little. True when the ball was lost or the level ended."""
        r = BALL_R
        # x
        self.bx += self.vx * dt
        if self.bx < r or self.bx > W - r:
            self.bx = max(r, min(W - r, self.bx))
            self.vx = -self.vx
        elif self._hit_brick():
            self.bx -= self.vx * dt
            self.vx = -self.vx
        # y
        self.by += self.vy * dt
        if self.by < HUD_H + 2 + r:
            self.by = HUD_H + 2 + r
            self.vy = abs(self.vy)
        elif self._hit_brick():
            self.by -= self.vy * dt
            self.vy = -self.vy
        # paddle (only when coming down)
        if self.vy > 0 and PADDLE_Y - r <= self.by <= PADDLE_Y + 4 and abs(self.bx - self.paddle_x) <= PADDLE_W / 2 + r:
            rel = max(-1.0, min(1.0, (self.bx - self.paddle_x) / (PADDLE_W / 2)))
            self.boost = min(MAX_BOOST, self.boost * 1.02)
            a = math.radians(rel * 60)
            self.vx, self.vy = self.speed * math.sin(a), -self.speed * math.cos(a)
            self.by = PADDLE_Y - r
        if not self.bricks:
            self.level += 1
            self.score += 100
            self.load_level()
            return True
        if self.by > H + r:
            self.lives -= 1
            if self.lives <= 0:
                self.game_over()
            else:
                self.ready("life")
            return True
        # keep it from going too flat
        if abs(self.vy) < 0.3 * self.speed:
            self.vy = math.copysign(0.3 * self.speed, self.vy or -1)
            self.vx = math.copysign(math.sqrt(max(0.0, self.speed ** 2 - self.vy ** 2)), self.vx or 1)
        return False

    def _hit_brick(self):
        r = BALL_R
        c0 = int((self.bx - r - LEFT) // (BRICK_W + GAP_X))
        c1 = int((self.bx + r - LEFT) // (BRICK_W + GAP_X))
        r0 = int((self.by - r - TOP) // (BRICK_H + GAP_Y))
        r1 = int((self.by + r - TOP) // (BRICK_H + GAP_Y))
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                b = self.bricks.get((row, col))
                if b is None:
                    continue
                x, y = brick_xy(row, col)
                if self.bx + r < x or self.bx - r > x + BRICK_W or self.by + r < y or self.by - r > y + BRICK_H:
                    continue
                b[1] -= 1
                if b[1] <= 0:
                    del self.bricks[(row, col)]
                    self.score += POINTS[b[0]]
                    if b[0] == "F" and self.rng.random() < DROP_CHANCE:
                        self.drops.append([x + BRICK_W / 2, y + BRICK_H / 2])
                self.field_key = None
                return True
        return False

    def _drops(self, dt):
        keep = []
        for d in self.drops:
            d[1] += DROP_SPEED * dt
            if PADDLE_Y - 4 <= d[1] <= PADDLE_Y + PADDLE_H and abs(d[0] - self.paddle_x) <= PADDLE_W / 2 + 6:
                self.score += 50
                if self.lives < MAX_LIVES:
                    self.lives += 1
                    self.flash = "+1 LIFE"
                else:
                    self.flash = "+50"
                self.flash_until = time.monotonic() + 1.2
                self.field_key = None
            elif d[1] < H + 10:
                keep.append(d)
        self.drops = keep

    def game_over(self):
        self.state = "over"
        if self.score > self.best:
            self.best, self.new_best = self.score, True
            save_best(self.best)
        self.changed()

    # ---------------------------------------------------------------- drawing
    def frame(self, st):
        bypass = bool(st.get("bypass"))
        if self.colors is None or self.colors.key != ui.THEME:
            self.colors = Colors(ui.THEME)
            self.sprites = {}
            self.changed()
        flash = self.flash if time.monotonic() < self.flash_until else ""
        key = (self.score, self.lives, self.level, bypass, flash, self.best, len(self.bricks),
               tuple(b[1] for b in self.bricks.values()))
        if self.field_key != key:
            self.field = self._draw_field(bypass, flash)
            self.field_key = key
        img = self.field.copy()
        for x, y in self.drops:
            self._paste(img, "drop", x, y)
        self._paste(img, "paddle", self.paddle_x, PADDLE_Y + PADDLE_H / 2)
        if self.state != "over":
            self._paste(img, "ball", self.bx, self.by)
        ov = self._overlay()
        if ov is not None:
            img.paste(ov, (0, 0), ov)
        return img

    def _paste(self, img, name, cx, cy):
        sp = self.sprites.get(name)
        if sp is None:
            sp = self.sprites[name] = self._sprite(name)
        img.paste(sp, (int(round(cx - sp.width / 2)), int(round(cy - sp.height / 2))), sp)

    def _sprite(self, name):
        col = self.colors
        if name == "ball":
            w = h = 9
        elif name == "paddle":
            w, h = PADDLE_W, PADDLE_H
        else:
            w, h = 16, 9
        im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if name == "ball":                               # a seed: a little teardrop with a shine
            c = w * S / 2
            rr = BALL_R * S
            d.ellipse([c - rr, c - rr, c + rr, c + rr], fill=col.ball)
            d.ellipse([c - rr * 0.55, c - rr * 0.6, c - rr * 0.05, c - rr * 0.1], fill=col.cream)
        else:                                            # half slice, flat top: rind, band, flesh, seeds
            ww, hh = w * S, h * S

            def half(inset, color):
                d.pieslice([inset, -hh + inset, ww - inset, hh - inset], 0, 180, fill=color)
            half(0, col.rind)
            half(hh * 0.17, col.band)
            half(hh * 0.30, col.flesh)
            for fx, fy in ((0.3, 0.3), (0.5, 0.5), (0.7, 0.3)):
                sx, sy = ww * fx, hh * fy
                d.ellipse([sx - S * 1.1, sy - S * 1.6, sx + S * 1.1, sy + S * 1.6], fill=col.seed)
        return im.reduce(S)

    def _draw_field(self, bypass, flash):
        col = self.colors
        c = ui.Canvas(bg=col.ground)
        # header
        c.rect(0, HUD_H, W, 1, fill=col.line)
        fl, fv = ui.font("barlow", 600, 11), ui.font("barlow", 700, 15)
        c.text(8, 15, "SCORE", fl, col.sage)
        c.text(8 + c.textw("SCORE ", fl), 15.5, f"{self.score}", fv, col.cream)
        mid = flash or f"LEVEL {self.level + 1}"
        if bypass:
            pw = c.textw("BYPASS", ui.font("barlow", 700, 11)) + 12
            c.rect(W / 2 - pw / 2, 4, pw, 15, fill=col.bypass, r=4)
            c.center(W / 2, 11.5, "BYPASS", ui.font("barlow", 700, 11), col.on_bypass)
        else:
            c.center(W / 2, 11.5, mid, fl, col.amber if flash else col.sage)
        for i in range(self.lives):                      # lives: little slices, right to left
            x = W - 14 - i * 17
            c.d.pieslice([(x - 7) * S, (7 - 7) * S, (x + 7) * S, (7 + 7) * S], 0, 180, fill=col.rind)
            c.d.pieslice([(x - 5) * S, (7 - 5) * S, (x + 5) * S, (7 + 5) * S], 0, 180, fill=col.flesh)
        # bricks
        for (row, cc), (kind, hits) in self.bricks.items():
            x, y = brick_xy(row, cc)
            if kind == "R":
                c.rect(x, y, BRICK_W, BRICK_H, fill=col.rind if hits > 1 else col.rind_cracked, r=3)
                if hits == 1:                            # cracked rind
                    c.d.line([((x + 10) * S, y * S), ((x + 15) * S, (y + 6) * S), ((x + 12) * S, (y + BRICK_H) * S)],
                             fill=col.ground, width=S)
            elif kind == "B":
                c.rect(x, y, BRICK_W, BRICK_H, fill=col.band, r=3)
            else:
                c.rect(x, y, BRICK_W, BRICK_H, fill=col.flesh, r=3)
                for sx in (x + 10, x + 24):
                    c.d.ellipse([(sx - 1.3) * S, (y + 4) * S, (sx + 1.3) * S, (y + 8.5) * S], fill=col.seed)
        return c.image()

    def _overlay(self):
        """Message in the middle of the field (None while playing)."""
        if self.state == "play":
            return None
        key = (self.state, self.why, self.level, self.score, self.best, self.new_best, self.colors.key)
        if key == self.overlay_key:
            return self.overlay
        col = self.colors
        if self.state == "ready" and self.why == "level" and self.level == 0 and self.score == 0:
            lines = [("MELON BREAKOUT", "title"), ("turn a knob to move the slice", "sub"),
                     ("press 4 to launch · press 1 to quit", "hint")]
        elif self.state == "ready" and self.why == "level":
            lines = [(f"Level {self.level + 1}", "title"), (self.level_name, "sub"), ("press 4 to launch", "hint")]
        elif self.state == "ready":
            lines = [(f"{self.lives} {'lives' if self.lives > 1 else 'life'} left", "title"),
                     ("press 4 to launch", "hint")]
        elif self.state == "paused":
            lines = [("Paused", "title"), ("press 4 to go on · press 1 to quit", "hint")]
        else:
            lines = [("Game over", "title"), (f"score {self.score}" + ("  ·  new best!" if self.new_best
                                                                     else f"  ·  best {self.best}"), "sub"),
                     ("press 4 to play again · press 1 to quit", "hint")]
        im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        fonts = {"title": ui.font("fredoka", 600, 24), "sub": ui.font("barlow", 600, 14),
                 "hint": ui.font("barlow", 600, 12)}
        colors = {"title": col.accent, "sub": col.cream, "hint": col.sage}
        gaps = {"title": 30, "sub": 22, "hint": 20}
        total = sum(gaps[k] for _, k in lines)
        width = max(d.textlength(t, font=fonts[k]) for t, k in lines) / S + 28
        y0 = 150 - total / 2
        r, g, b = themes._rgb(col.ground)
        d.rounded_rectangle([(W / 2 - width / 2) * S, (y0 - 8) * S, (W / 2 + width / 2) * S, (y0 + total + 4) * S],
                            radius=10 * S, fill=(r, g, b, 225), outline=col.line, width=S)
        y = y0
        for t, k in lines:
            y += gaps[k]
            d.text((W / 2 * S, (y - 6) * S), t, font=fonts[k], fill=colors[k], anchor="ms")
        self.overlay = im.reduce(S)
        self.overlay_key = key
        return self.overlay


def brick_xy(row, col):
    return LEFT + col * (BRICK_W + GAP_X), TOP + row * (BRICK_H + GAP_Y)
