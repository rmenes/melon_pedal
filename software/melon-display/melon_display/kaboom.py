"""Melon Kaboom: a Kaboom!-style catching game on the pedal's screen, in the Melon branding.

The Mad Melon runs along the top and throws little melons. Catch them in your stack of half slices.
Miss one and every melon in the air goes splat, you lose a slice and the wave starts again a step
easier. Each wave throws more melons, faster. A slice comes back every 1000 points (up to three).

Controls:  turn any knob   = move the slices (NexFoot knob: its position is where they are)
           press 2, 3 or 4 = start the wave · pause / go on · play again
           press 1         = quit (handled by melon-pedald)
"""
import math
import random
import time

from PIL import ImageDraw

from . import gamekit as kit, ui
from .gamekit import H, HUD_H, W

NAME = "kaboom"
BOMBER_Y, LEDGE_Y = 41, 57
BOWL_W, BOWL_H = 46, 13
BOWL_Y = [201, 215, 229]                # centre of each slice, top to bottom
BOMB_R = 5.5
CLICK_PX = 10
# wave: melons thrown, fall speed (px/s), seconds between throws, Mad Melon speed (px/s), points per catch
WAVES = [(10, 80, 0.85, 70), (20, 100, 0.7, 90), (30, 120, 0.58, 110), (40, 140, 0.48, 130),
         (50, 160, 0.4, 150), (75, 180, 0.33, 170), (100, 200, 0.28, 190), (150, 220, 0.24, 210)]
SPLAT_SECONDS = 1.0


class Game:
    PAD_RATE = 30                       # game controller: clicks per second at full tilt

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.best = kit.load_best(NAME)
        self.clock = kit.Clock()
        self.colors = None
        self.sprites = {}
        self.bg_key = self.head_key = self.ov_key = None
        self.x = W / 2
        self.target = None
        self.new_game()

    # ---------------------------------------------------------------- state
    def new_game(self):
        self.score, self.bowls, self.wave = 0, 3, 0
        self.next_bonus = 1000
        self.new_best = False
        self.mx, self.mdir = W / 2, 1
        self.start_wave("first")

    def start_wave(self, why):
        n, self.fall, self.every, self.mspeed = WAVES[min(self.wave, len(WAVES) - 1)]
        self.left = n                   # melons still to throw
        self.bombs = []                 # [x, y]
        self.splats = []                # [x, y, start]
        self.next_throw = 0.4
        self.next_turn = self.rng.uniform(0.3, 1.2)
        self.state, self.why = "ready", why
        self.ov_key = None

    @property
    def points(self):
        return min(self.wave + 1, len(WAVES))

    # ---------------------------------------------------------------- input
    def turn(self, d=None, abs=None):
        lo, hi = BOWL_W / 2 + 2, W - BOWL_W / 2 - 2
        if abs is not None:
            self.target = lo + max(0.0, min(1.0, float(abs))) * (hi - lo)
        elif d:
            self.target = None
            self.x = max(lo, min(hi, self.x + float(d) * CLICK_PX))

    def press(self, k=3):
        if self.state == "ready":
            self.state = "play"
            self.clock.reset()
        elif self.state == "play":
            self.state = "paused"
        elif self.state == "paused":
            self.state = "play"
            self.clock.reset()
        elif self.state == "over":
            self.new_game()
        self.ov_key = None

    # ---------------------------------------------------------------- game
    def update(self, now=None):
        now_m = time.monotonic() if now is None else now
        dt = self.clock.tick(now)
        if self.target is not None:
            self.x += (self.target - self.x) * min(1.0, dt * 20)
        self.splats = [s for s in self.splats if now_m - s[2] < SPLAT_SECONDS]
        if self.state == "splat":
            if not self.splats:
                if self.bowls <= 0:
                    self.game_over()
                else:
                    self.start_wave("missed")
            return
        if self.state != "play" or dt <= 0:
            return
        # the Mad Melon runs about
        self.next_turn -= dt
        if self.next_turn <= 0:
            self.mdir = self.rng.choice((-1, 1))
            self.next_turn = self.rng.uniform(0.25, 1.1)
        self.mx += self.mdir * self.mspeed * dt
        if self.mx < 24 or self.mx > W - 24:
            self.mx = max(24, min(W - 24, self.mx))
            self.mdir = -self.mdir
        # throws
        self.next_throw -= dt
        if self.left > 0 and self.next_throw <= 0:
            self.bombs.append([self.mx, BOMBER_Y + 10])
            self.left -= 1
            self.next_throw = self.every
        # falls and catches
        keep = []
        for b in self.bombs:
            b[1] += self.fall * dt
            caught = False
            for i in range(self.bowls):
                if abs(b[1] - BOWL_Y[i]) <= BOWL_H / 2 + 2 and abs(b[0] - self.x) <= BOWL_W / 2 + 2:
                    caught = True
                    break
            if caught:
                self.score += self.points
                if self.score >= self.next_bonus:
                    self.next_bonus += 1000
                    self.bowls = min(3, self.bowls + 1)
            elif b[1] > H + BOMB_R:
                return self.missed(now_m)
            else:
                keep.append(b)
        self.bombs = keep
        if self.left == 0 and not self.bombs:
            self.wave += 1
            self.start_wave("next")

    def missed(self, now):
        self.splats = [[b[0], min(b[1], H - 6), now] for b in self.bombs]
        self.bombs = []
        self.bowls -= 1
        self.wave = max(0, self.wave - 1)
        self.state = "splat"

    def game_over(self):
        self.state = "over"
        if self.score > self.best:
            self.best, self.new_best = self.score, True
            kit.save_best(NAME, self.best)
        self.ov_key = None

    # ---------------------------------------------------------------- drawing
    def frame(self, st):
        if self.colors is None or self.colors.key != ui.THEME:
            self.colors = kit.Colors(ui.THEME)
            self.sprites = {}
            self.bg_key = self.head_key = self.ov_key = None
        col = self.colors
        if self.bg_key != col.key:
            c = ui.Canvas(bg=col.ground)
            c.rect(0, LEDGE_Y, W, 2, fill=col.line)
            self.bg, self.bg_key = c.image(), col.key
        img = self.bg.copy()
        now = time.monotonic()
        d = ImageDraw.Draw(img)
        sp = self._sprite
        mad = "mad" if self.state in ("play", "splat") else "calm"
        kit.paste(img, sp(mad), self.mx, BOMBER_Y)
        for b in self.bombs:
            kit.paste(img, sp("bomb"), b[0], b[1])
        for x, y, t0 in self.splats:                    # splat: flesh drops flying out
            t = max(0.0, min(1.0, (now - t0) / SPLAT_SECONDS))
            for k in range(8):
                a = k * 0.785 + 0.3
                r = 4 + 22 * t
                px, py = x + r * math.cos(a), y + r * math.sin(a) * 0.6 - 10 * t
                s = 3.2 * (1 - t) + 0.8
                d.ellipse([px - s, py - s, px + s, py + s], fill=col.flesh)
            d.ellipse([x - 6 * (1 - t) - 1, y - 4, x + 6 * (1 - t) + 1, y + 4], fill=col.flesh)
        if self.state != "over":
            for i in range(self.bowls):
                kit.paste(img, sp("bowl"), self.x, BOWL_Y[i])
        img.paste(self._header(st), (0, 0))
        ov = self._overlay()
        if ov is not None:
            img.paste(ov, (0, 0), ov)
        return img

    def _sprite(self, name):
        s = self.sprites.get(name)
        if s is None:
            col = self.colors
            if name == "bomb":
                s = kit.whole_melon(col, BOMB_R)
            elif name == "bowl":
                s = kit.half_slice(col, BOWL_W, BOWL_H)
            else:
                s = kit.whole_melon(col, 14, face=True, angry=(name == "mad"))
            self.sprites[name] = s
        return s

    def _header(self, st):
        label = f"WAVE {self.wave + 1} · {self.points} PT{'S' if self.points > 1 else ''} A MELON"
        key = (self.score, self.bowls, label, bool(st.get("bypass")), self.colors.key)
        if key != self.head_key:
            c = ui.Canvas(bg=self.colors.ground, size=(W, HUD_H + 1))
            kit.header(c, self.colors, self.score, self.bowls, label, bool(st.get("bypass")))
            self.head, self.head_key = c.image(), key
        return self.head

    def _overlay(self):
        if self.state in ("play", "splat"):
            return None
        key = (self.state, self.why, self.wave, self.score, self.new_best, self.colors.key)
        if key == self.ov_key:
            return self.ov
        if self.state == "ready" and self.why == "first":
            lines = [("MELON KABOOM", "title"), ("catch the Mad Melon's melons", "sub"),
                     ("turn = move · 4 = start · 1 = quit", "hint")]
        elif self.state == "ready" and self.why == "missed":
            lines = [("Splat!", "title"), (f"{self.bowls} slice{'s' if self.bowls > 1 else ''} left · "
                                           f"wave {self.wave + 1}", "sub"), ("press 4 when ready", "hint")]
        elif self.state == "ready":
            lines = [(f"Wave {self.wave + 1}", "title"), (f"{WAVES[min(self.wave, len(WAVES) - 1)][0]} melons",
                                                          "sub"), ("press 4 when ready", "hint")]
        elif self.state == "paused":
            lines = [("Paused", "title"), ("press 4 to go on · press 1 to quit", "hint")]
        else:
            lines = [("Game over", "title"),
                     (f"score {self.score}" + ("  ·  new best!" if self.new_best else f"  ·  best {self.best}"), "sub"),
                     ("press 4 to play again · press 1 to quit", "hint")]
        self.ov, self.ov_key = kit.overlay(self.colors, lines, cy=128), key
        return self.ov
