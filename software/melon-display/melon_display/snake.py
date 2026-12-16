"""Melon Snake: a snake game on the pedal's screen, in the Melon branding.

A striped watermelon snake eats melon slices and grows. Now and then a golden canary melon
shows up for a few seconds: worth more, and the snake grows more. Don't hit the rind (the
border) or yourself. It speeds up as it grows.

Controls:  turn any knob clockwise / anticlockwise = turn right / left (one click = one turn;
           quick double clicks are remembered, so a U-turn works)
           press 2, 3 or 4 = start · pause / go on · play again
           press 1         = quit (handled by melon-pedald)
"""
import random
import time

from . import gamekit as kit, themes, ui
from .gamekit import H, HUD_H, W

NAME = "snake"
CELL = 12
COLS, ROWS = 26, 17
X0 = (W - COLS * CELL) // 2
Y0 = HUD_H + 4 + ((H - HUD_H - 6) - ROWS * CELL) // 2
DIRS = [(1, 0), (0, 1), (-1, 0), (0, -1)]       # right, down, left, up (clockwise)
GOLD_EVERY, GOLD_SECONDS = 5, 6.0


class Game:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.best = kit.load_best(NAME)
        self.clock = kit.Clock()
        self.knob = kit.Knob(step=0.06)
        self.colors = None
        self.sprites = {}
        self.bg_key = self.head_key = self.ov_key = None
        self.new_game()

    # ---------------------------------------------------------------- state
    def new_game(self):
        cx, cy = COLS // 2 - 3, ROWS // 2
        self.body = [(cx + 2, cy), (cx + 1, cy), (cx, cy)]     # head first
        self.dir = 0
        self.turns = []                 # turns waiting for the next step (+1 right, -1 left)
        self.grow = 0
        self.score, self.eaten = 0, 0
        self.new_best = False
        self.acc = 0.0
        self.gold, self.gold_until = None, 0.0
        self.food = self.free_cell()
        self.state, self.why = "ready", "first"
        self.ov_key = None

    def free_cell(self):
        taken = set(self.body) | ({self.gold} if getattr(self, "gold", None) else set()) \
            | ({self.food} if getattr(self, "food", None) else set())
        while True:
            c = (self.rng.randrange(COLS), self.rng.randrange(ROWS))
            if c not in taken:
                return c

    @property
    def step_time(self):
        return max(0.065, 0.16 - 0.0035 * len(self.body))

    # ---------------------------------------------------------------- input
    def turn(self, d=None, abs=None):
        n = self.knob.clicks(d, abs)
        if n == 0 or self.state not in ("play", "ready"):
            return
        for _ in range(min(2, abs_(n))):
            if len(self.turns) < 2:
                self.turns.append(1 if n > 0 else -1)
        if self.state == "ready":       # turning starts the game too
            self.state = "play"
            self.clock.reset()
            self.ov_key = None

    def pad(self, x, y):
        """Game controller: steer by direction (D-pad / stick), no left / right turning needed."""
        if abs(x) < 0.5 and abs(y) < 0.5:
            return
        nd = (0 if x > 0 else 2) if abs(x) >= abs(y) else (1 if y > 0 else 3)
        planned = self.dir
        for t in self.turns:
            planned = t[1] if isinstance(t, tuple) else (planned + t) % 4
        if nd in (planned, (planned + 2) % 4) or len(self.turns) >= 2:
            return
        self.turns.append(("to", nd))
        if self.state == "ready":
            self.state = "play"
            self.clock.reset()
            self.ov_key = None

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
        dt = self.clock.tick(now)
        if self.gold and time.monotonic() > self.gold_until:
            self.gold = None
        if self.state != "play" or dt <= 0:
            return
        self.acc += dt
        while self.acc >= self.step_time and self.state == "play":
            self.acc -= self.step_time
            self.step()

    def step(self):
        if self.turns:
            t = self.turns.pop(0)
            self.dir = t[1] if isinstance(t, tuple) else (self.dir + t) % 4
        dx, dy = DIRS[self.dir]
        hx, hy = self.body[0]
        head = (hx + dx, hy + dy)
        tail_moves = self.grow == 0
        body = self.body[:-1] if tail_moves else self.body
        if not (0 <= head[0] < COLS and 0 <= head[1] < ROWS) or head in body:
            return self.game_over()
        self.body.insert(0, head)
        if self.grow:
            self.grow -= 1
        else:
            self.body.pop()
        if head == self.food:
            self.score += 10
            self.grow += 2
            self.eaten += 1
            self.food = self.free_cell()
            if self.eaten % GOLD_EVERY == 0 and self.gold is None:
                self.gold, self.gold_until = self.free_cell(), time.monotonic() + GOLD_SECONDS
        elif head == self.gold:
            self.score += 50
            self.grow += 3
            self.gold = None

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
            c.rect(X0 - 4, Y0 - 4, COLS * CELL + 8, ROWS * CELL + 8, outline=col.rind, width=3, r=7)
            for gx in range(COLS):                      # faint seed dots on the grid
                for gy in range(ROWS):
                    if (gx + gy) % 2 == 0:
                        cx, cy = X0 + gx * CELL + CELL / 2, Y0 + gy * CELL + CELL / 2
                        c.circle(cx, cy, 0.7, fill=ui.RULE)
            self.bg, self.bg_key = c.image(), col.key
        img = self.bg.copy()
        sp = self._sprite
        kit.paste(img, sp("food"), *self.center(self.food))
        if self.gold and (self.gold_until - time.monotonic() > 1.5 or int(time.monotonic() * 6) % 2):
            kit.paste(img, sp("gold"), *self.center(self.gold))
        for i in range(len(self.body) - 1, 0, -1):
            kit.paste(img, sp("body0" if i % 2 else "body1"), *self.center(self.body[i]))
        kit.paste(img, sp(f"head{self.dir}"), *self.center(self.body[0]))
        img.paste(self._header(st), (0, 0))
        ov = self._overlay()
        if ov is not None:
            img.paste(ov, (0, 0), ov)
        return img

    @staticmethod
    def center(cell):
        return X0 + cell[0] * CELL + CELL / 2, Y0 + cell[1] * CELL + CELL / 2

    def _sprite(self, name):
        s = self.sprites.get(name)
        if s is not None:
            return s
        col = self.colors
        if name == "food":
            s = kit.half_slice(col, CELL + 2, 8, seeds=2)
        elif name == "gold":
            gold = kit.Colors(themes.DEFAULT)
            gold.rind = "#F6C915"                       # a canary melon
            gold.rind_cracked = gold.band = "#FFF4D2"
            s = kit.whole_melon(gold, CELL / 2)
        elif name.startswith("body"):
            fill = col.rind if name == "body0" else themes.mix(col.rind, col.ground, 0.35)

            def draw(d, k):
                d.rounded_rectangle([k * 0.5, k * 0.5, (CELL - 0.5) * k, (CELL - 0.5) * k], radius=3 * k, fill=fill)
                d.line([(k * 3, CELL * k / 2), ((CELL - 3) * k, CELL * k / 2)], fill=col.band, width=k)
            s = kit.sprite(CELL, CELL, draw)
        else:                                           # head: a slice-coloured face looking ahead
            dx, dy = DIRS[int(name[-1])]

            def draw(d, k):
                d.rounded_rectangle([0, 0, CELL * k, CELL * k], radius=5 * k, fill=col.rind)
                d.rounded_rectangle([1.5 * k, 1.5 * k, (CELL - 1.5) * k, (CELL - 1.5) * k], radius=4 * k,
                                    fill=col.flesh)
                cx, cy = CELL * k / 2 + dx * 2 * k, CELL * k / 2 + dy * 2 * k
                for sx in (-1, 1):
                    ex, ey = cx + (-dy) * sx * 2.6 * k, cy + dx * sx * 2.6 * k
                    d.ellipse([ex - 1.5 * k, ey - 1.5 * k, ex + 1.5 * k, ey + 1.5 * k], fill=col.cream)
                    d.ellipse([ex - 0.7 * k + dx * 0.5 * k, ey - 0.7 * k + dy * 0.5 * k,
                               ex + 0.7 * k + dx * 0.5 * k, ey + 0.7 * k + dy * 0.5 * k], fill=col.ground)
            s = kit.sprite(CELL, CELL, draw)
        self.sprites[name] = s
        return s

    def _header(self, st):
        label = f"LENGTH {len(self.body)}" + (" · GOLD MELON!" if self.gold else "")
        key = (self.score, label, bool(st.get("bypass")), self.colors.key)
        if key != self.head_key:
            c = ui.Canvas(bg=self.colors.ground, size=(W, HUD_H + 1))
            kit.header(c, self.colors, self.score, 0, label, bool(st.get("bypass")), life_icon=False)
            fv = ui.font("barlow", 600, 11)
            c.text(W - 8, 15, f"BEST {self.best}", fv, self.colors.sage, anchor="rs")
            self.head, self.head_key = c.image(), key
        return self.head

    def _overlay(self):
        if self.state == "play":
            return None
        key = (self.state, self.score, self.new_best, self.colors.key)
        if key == self.ov_key:
            return self.ov
        if self.state == "ready":
            lines = [("MELON SNAKE", "title"), ("turn a knob right / left to steer", "sub"),
                     ("turn or press 4 to start · 1 = quit", "hint")]
        elif self.state == "paused":
            lines = [("Paused", "title"), ("press 4 to go on · press 1 to quit", "hint")]
        else:
            lines = [("Game over", "title"),
                     (f"score {self.score} · length {len(self.body)}" +
                      ("  ·  new best!" if self.new_best else ""), "sub"),
                     ("press 4 to play again · press 1 to quit", "hint")]
        self.ov, self.ov_key = kit.overlay(self.colors, lines, cy=132), key
        return self.ov


def abs_(n):
    return n if n >= 0 else -n
