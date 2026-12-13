"""Melon Tempest: a Tempest-style tube shooter on the pedal's screen, in the Melon branding.

You look down a melon cut in 16 lanes. Seeds come up from the middle towards the rind; your little
half slice rides the rind and fires on its own. A seed that reaches the rind becomes a crawler that
creeps along the rind towards you. Once per level the zapper clears every seed on screen.

Controls:  turn any knob   = move round the rind (NexFoot knob: its position is your lane)
           press 4         = start · zapper (once per level) · play again
           press 2 or 3    = pause / go on
           press 1         = quit (handled by melon-pedald)
"""
import math
import random
import time

from PIL import ImageDraw

from . import gamekit as kit, ui
from .gamekit import H, HUD_H, S, W

NAME = "tempest"
N = 16                                  # lanes
CX, CY = W / 2, HUD_H + (H - HUD_H) / 2 + 2
RX, RY = 132, 100                       # rind size
INNER = 0.12                            # the far end of the tube, as a part of the rind size
LIVES = 3
FIRE_EVERY, MAX_SHOTS, SHOT_SPEED = 0.2, 5, 1.9
HIT_FLASH = 0.8


def _circle(a):
    return 1.0


def _square(a):                         # rounded square, a "cube cut"
    c, s = abs(math.cos(a)), abs(math.sin(a))
    return 1.0 / max(c, s) ** 0.85 * 0.82


def _flower(a):                         # a melon cut with scalloped rind
    return 0.86 + 0.14 * math.cos(4 * a)


def _seed(a):                           # a seed shape: pointed at the top
    return 0.78 + 0.22 * math.sin(a + math.pi / 2) ** 2 * (1 if math.sin(a) < 0 else 0.4)


SHAPES = [("Whole Melon", _circle), ("Cube Cut", _square), ("Scalloped Rind", _flower), ("The Seed", _seed)]


def depth(z):
    """0 = far end (middle of the screen), 1 = rind. Perspective: far things bunch up in the middle."""
    return INNER + (1 - INNER) * z * z


class Game:
    PAD_RATE = 9                        # game controller: lanes per second at full tilt
    A_IN_PLAY = True                    # controller A while playing = zapper

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.best = kit.load_best(NAME)
        self.clock = kit.Clock()
        self.colors = None
        self.tube_key = self.head_key = self.ov_key = None
        self.lane = 0
        self.new_game()

    # ---------------------------------------------------------------- state
    def new_game(self):
        self.score, self.lives, self.level = 0, LIVES, 0
        self.new_best = False
        self.load_level()

    def load_level(self):
        self.shape_name, f = SHAPES[self.level % len(SHAPES)]
        self.spokes = []                # outer (rind) point of each spoke
        for i in range(N):
            a = 2 * math.pi * i / N - math.pi / 2
            r = f(a)
            self.spokes.append((CX + RX * r * math.cos(a), CY + RY * r * math.sin(a)))
        self.queue = 10 + 4 * self.level          # seeds still to come
        self.spawn_every = max(0.45, 1.3 - 0.08 * self.level)
        self.zaps = 1
        self.claws = {}
        self.tube_key = None
        self.reset_field()
        self.ready("level")

    def reset_field(self):
        self.seeds = []                 # [lane, z, speed, next lane jump]
        self.crawlers = []              # [lane position (float)]
        self.shots = []                 # [lane, z]
        self.next_spawn = 0.8
        self.next_fire = 0.0
        self.flash, self.flash_until = "", 0.0
        self.hit_until = 0.0

    def ready(self, why):
        self.state, self.why = "ready", why
        self.ov_key = None

    @property
    def seed_speed(self):
        return 0.24 + 0.03 * self.level

    # ---------------------------------------------------------------- input
    def turn(self, d=None, abs=None):
        if abs is not None:
            self.lane = min(N - 1, int(max(0.0, min(1.0, float(abs))) * N))
        elif d:
            self.lane = (self.lane + max(-3, min(3, int(d)))) % N

    def press(self, k=3):
        if self.state == "ready":
            self.state = "play"
            self.clock.reset()
        elif self.state == "play" and k == 3:
            self.zap()
        elif self.state == "play":
            self.state = "paused"
        elif self.state == "paused":
            self.state = "play"
            self.clock.reset()
        elif self.state == "over":
            self.new_game()
        self.ov_key = None

    def zap(self):
        if self.zaps <= 0 or not (self.seeds or self.crawlers):
            return
        self.zaps -= 1
        self.score += 50 * (len(self.seeds) + len(self.crawlers))
        self.seeds, self.crawlers = [], []
        self.flash, self.flash_until = "ZAP!", time.monotonic() + 1.0

    # ---------------------------------------------------------------- game
    def update(self, now=None):
        dt = self.clock.tick(now)
        if self.state != "play" or dt <= 0:
            return
        # new seeds from the far end
        self.next_spawn -= dt
        if self.queue > 0 and self.next_spawn <= 0:
            self.queue -= 1
            self.next_spawn = self.spawn_every * self.rng.uniform(0.6, 1.3)
            jumps = self.level >= 1 and self.rng.random() < 0.4
            self.seeds.append([self.rng.randrange(N), 0.0, self.seed_speed * self.rng.uniform(0.8, 1.25),
                               self.rng.uniform(0.6, 1.4) if jumps else None])
        # fire on its own
        self.next_fire -= dt
        if self.next_fire <= 0 and len(self.shots) < MAX_SHOTS:
            self.shots.append([self.lane, 1.0])
            self.next_fire = FIRE_EVERY
        # move
        for s in self.seeds:
            s[1] += s[2] * dt
            if s[3] is not None:
                s[3] -= dt
                if s[3] <= 0:
                    s[0] = (s[0] + self.rng.choice((-1, 1))) % N
                    s[3] = self.rng.uniform(0.6, 1.4)
        for sh in self.shots:
            sh[1] -= SHOT_SPEED * dt
        speed = 1.1 + 0.12 * self.level
        for c in self.crawlers:
            diff = (self.lane - c[0] + N / 2) % N - N / 2      # shortest way round
            c[0] = (c[0] + max(-speed * dt, min(speed * dt, diff))) % N
        self._hits()
        # seeds reaching the rind become crawlers
        keep = []
        for s in self.seeds:
            if s[1] >= 1.0:
                self.crawlers.append([float(s[0])])
            else:
                keep.append(s)
        self.seeds = keep
        self.shots = [sh for sh in self.shots if sh[1] > 0]
        # caught?
        for c in self.crawlers:
            if round(c[0]) % N == self.lane:
                return self.lose_life()
        if self.queue == 0 and not self.seeds and not self.crawlers:
            self.level += 1
            self.score += 500
            self.load_level()

    def _hits(self):
        for sh in self.shots:
            for s in self.seeds:
                if s[0] == sh[0] and sh[1] - 0.05 <= s[1] <= sh[1] + 0.07:
                    self.seeds.remove(s)
                    self.score += 50 + 10 * self.level
                    sh[1] = -1
                    break
            else:
                if sh[1] > 0.9:
                    for c in self.crawlers:
                        if round(c[0]) % N == sh[0]:
                            self.crawlers.remove(c)
                            self.score += 150
                            sh[1] = -1
                            break

    def lose_life(self):
        self.lives -= 1
        self.hit_until = time.monotonic() + HIT_FLASH
        self.queue += len(self.seeds) + len(self.crawlers)     # they come back
        self.reset_field()
        self.hit_until = time.monotonic() + HIT_FLASH
        if self.lives <= 0:
            self.state = "over"
            if self.score > self.best:
                self.best, self.new_best = self.score, True
                kit.save_best(NAME, self.best)
        else:
            self.ready("life")
        self.ov_key = None

    # ---------------------------------------------------------------- drawing
    def point(self, spoke, z):
        ox, oy = self.spokes[spoke % N]
        e = depth(z)
        return CX + (ox - CX) * e, CY + (oy - CY) * e

    def lane_mid(self, lane, z):
        ax, ay = self.point(lane, z)
        bx, by = self.point(lane + 1, z)
        return (ax + bx) / 2, (ay + by) / 2

    def frame(self, st):
        if self.colors is None or self.colors.key != ui.THEME:
            self.colors = kit.Colors(ui.THEME)
            self.tube_key = self.head_key = self.ov_key = None
            self.claws, self._seeds = {}, {}
        col = self.colors
        if self.tube_key != (self.level, col.key):
            self.tube = self._draw_tube()
            self.tube_key = (self.level, col.key)
        img = self.tube.copy()
        d = ImageDraw.Draw(img)
        # your lane
        hl = [self.point(self.lane, 0), self.point(self.lane, 1), self.point(self.lane + 1, 1),
              self.point(self.lane + 1, 0)]
        d.line(hl + [hl[0]], fill=col.accent, width=1)
        # seeds and crawlers
        for s in self.seeds:
            x, y = self.lane_mid(s[0], s[1])
            kit.paste(img, self._seed_sprite(depth(s[1]), False), x, y)
        for c in self.crawlers:
            x, y = self.lane_mid(int(round(c[0])) % N, 1.0)
            kit.paste(img, self._seed_sprite(1.0, True), x, y)
        # shots
        for sh in self.shots:
            x, y = self.lane_mid(sh[0], sh[1])
            r = 1 + 1.6 * depth(sh[1])
            d.ellipse([x - r, y - r, x + r, y + r], fill=col.accent)
        # you
        if self.state != "over":
            x, y = self.lane_mid(self.lane, 1.0)
            kit.paste(img, self._claw(self.lane), x, y)
        if time.monotonic() < self.hit_until:          # caught: the rind flashes
            pts = [self.point(i, 1) for i in range(N)]
            d.line(pts + [pts[0]], fill=col.bypass, width=3)
        head = self._header(st)
        img.paste(head, (0, 0))
        ov = self._overlay()
        if ov is not None:
            img.paste(ov, (0, 0), ov)
        return img

    def _draw_tube(self):
        col = self.colors
        c = ui.Canvas(bg=col.ground)
        S2 = S
        for z in (0.45, 0.7, 0.88):                     # depth rings
            pts = [self.point(i, z) for i in range(N)]
            c.d.line([(x * S2, y * S2) for x, y in pts + [pts[0]]], fill=ui.RULE, width=S2)
        for i in range(N):                              # lane spokes
            (ax, ay), (bx, by) = self.point(i, 0), self.point(i, 1)
            c.d.line([(ax * S2, ay * S2), (bx * S2, by * S2)], fill=col.line, width=S2)
        inner = [self.point(i, 0) for i in range(N)]
        c.d.line([(x * S2, y * S2) for x, y in inner + [inner[0]]], fill=col.band, width=S2)
        rind = [self.point(i, 1) for i in range(N)]
        c.d.line([(x * S2, y * S2) for x, y in rind + [rind[0]]], fill=col.rind, width=3 * S2, joint="curve")
        return c.image()

    def _header(self, st):
        flash = self.flash if time.monotonic() < self.flash_until else ""
        label = f"LEVEL {self.level + 1}" + (" · ZAP READY" if self.zaps else "")
        key = (self.score, self.lives, label, bool(st.get("bypass")), flash, self.colors.key)
        if key != self.head_key:
            c = ui.Canvas(bg=self.colors.ground, size=(W, HUD_H + 1))
            kit.header(c, self.colors, self.score, self.lives, label, bool(st.get("bypass")), flash)
            self.head, self.head_key = c.image(), key
        return self.head

    def _seed_sprite(self, e, crawler):
        size = round(e * 10) / 10
        key = (size, crawler)
        sp = self._seeds.get(key)
        if sp is None:
            col = self.colors
            w, h = max(3, 9 * size), max(4, 12 * size)
            sp = kit.seed(col.flesh if crawler else col.cream, w + (3 if crawler else 0), h + (2 if crawler else 0),
                          outline=col.rind if crawler else None)
            self._seeds[key] = sp
        return sp

    def _claw(self, lane):
        sp = self.claws.get(lane)
        if sp is None:
            (ax, ay), (bx, by) = self.point(lane, 1), self.point(lane + 1, 1)
            mx, my = (ax + bx) / 2, (ay + by) / 2
            nx, ny = by - ay, -(bx - ax)                # edge normal, pointing out of the tube
            if nx * (mx - CX) + ny * (my - CY) < 0:
                nx, ny = -nx, -ny
            phi = math.degrees(math.atan2(ny, nx))
            w = max(16, min(30, math.hypot(bx - ax, by - ay) * 0.95))
            sp = kit.rotated(kit.half_slice(self.colors, w, w * 0.45, seeds=2), 90 - phi)
            self.claws[lane] = sp
        return sp

    def _overlay(self):
        if self.state == "play":
            return None
        key = (self.state, self.why, self.level, self.lives, self.score, self.new_best, self.colors.key)
        if key == self.ov_key:
            return self.ov
        if self.state == "ready" and self.why == "level" and self.level == 0 and self.score == 0:
            lines = [("MELON TEMPEST", "title"), ("ride the rind · it fires on its own", "sub"),
                     ("turn = move · 4 = start / zapper · 1 = quit", "hint")]
        elif self.state == "ready" and self.why == "level":
            lines = [(f"Level {self.level + 1}", "title"), (self.shape_name, "sub"), ("press 4 to go", "hint")]
        elif self.state == "ready":
            lines = [(f"{self.lives} {'lives' if self.lives > 1 else 'life'} left", "title"), ("press 4 to go", "hint")]
        elif self.state == "paused":
            lines = [("Paused", "title"), ("press 2 to go on · press 1 to quit", "hint")]
        else:
            lines = [("Game over", "title"),
                     (f"score {self.score}" + ("  ·  new best!" if self.new_best else f"  ·  best {self.best}"), "sub"),
                     ("press 4 to play again · press 1 to quit", "hint")]
        self.ov, self.ov_key = kit.overlay(self.colors, lines, cy=CY + 4), key
        return self.ov
