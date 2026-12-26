"""Meloom's pictures, drawn here (nothing is copied from anywhere): melons, slices, the melon hero's face, the
logo, title and help pages. Everything is made larger and scaled down, as RGBA images; build.py turns them into
Doom's format and colours.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

INK, GROUND, SURFACE = (13, 22, 16), (22, 44, 30), (30, 58, 43)
RIND, RIND_LIGHT, PITH = (28, 92, 40), (110, 196, 92), (226, 242, 200)
FLESH, FLESH_DARK, SEED = (255, 88, 110), (200, 36, 60), (30, 16, 14)
CREAM, LIME = (243, 236, 214), (166, 224, 122)
GOLD, GOLD_DARK, AMBER = (255, 210, 60), (200, 130, 20), (255, 181, 71)
SS = 4
LOGO, LOGO_AT = (286, 60), (17, 2)       # the same on the title page and over the menu, so that they cover each other


def down(img, k=SS):
    """Scaled down by k with clean edges (colours of see-through pixels don't bleed in)."""
    a = np.asarray(img.convert("RGBA"), dtype=np.float32)
    h, w = a.shape[0] // k, a.shape[1] // k
    a = a[:h * k, :w * k].reshape(h, k, w, k, 4)
    alpha = a[..., 3:]
    rgb = (a[..., :3] * alpha).sum((1, 3)) / np.maximum(alpha.sum((1, 3)), 1)
    out = np.concatenate([rgb, alpha.mean((1, 3))], -1)
    return Image.fromarray(out.round().astype(np.uint8), "RGBA")


def outlined(img, colour=INK):
    """A dark line around the picture, one pixel wide, inside its edge (keeps sprites readable on any wall)."""
    a = np.array(img)
    solid = np.pad(a[..., 3] >= 128, 1)
    inner = solid[:-2, 1:-1] & solid[2:, 1:-1] & solid[1:-1, :-2] & solid[1:-1, 2:]
    edge = solid[1:-1, 1:-1] & ~inner
    a[edge, :3] = (a[edge, :3] * 0.35 + np.array(colour) * 0.65).astype(np.uint8)
    return Image.fromarray(a, "RGBA")


def lifted(img, by=2, plate=False):
    """Lettering with a dark rim `by` pixels wide (or on a dark plate), readable on any background; the picture grows."""
    a = np.pad(np.array(img.convert("RGBA")), ((by, by), (by, by), (0, 0)))
    solid = a[..., 3] >= 128
    if plate:
        rim = np.ones_like(solid)
        rim[[0, 0, -1, -1], [0, -1, 0, -1]] = False
    else:
        rim = solid.copy()
        for dy in range(-by, by + 1):
            for dx in range(-by, by + 1):
                if dx * dx + dy * dy <= by * by + 1:
                    rim |= np.roll(solid, (dy, dx), (0, 1))
    a[rim & ~solid] = INK + (255,)
    return Image.fromarray(a, "RGBA")


# ------------------------------------------------------------------------------------ the melon with a face
def ball(w, h, yaw=0.0, mood=None, mouth=0.35, look=0.0, gold=False, hurt=0, cracks=0.0, glow=False, seed=1):
    """A round watermelon, w x h pixels, turned `yaw` degrees (+ = its face goes to the right).

    mood: None (no face), "calm", "angry", "grin", "ouch", "pain", "dead".  mouth: how far open (0-1).
    hurt: 0-4 bites and juice (the status bar's face).  cracks: 0-1, about to burst."""
    k = SS
    y, x = np.mgrid[0:h * k, 0:w * k].astype(np.float32)
    x, y = (x + 0.5) / (w * k) * 2 - 1, (y + 0.5) / (h * k) * 2 - 1
    r2 = x * x + y * y
    inside = r2 <= 0.985
    z = np.sqrt(np.maximum(0, 1 - r2))
    lon = np.arctan2(x, z) - math.radians(yaw)
    lon = (lon + math.pi) % (2 * math.pi) - math.pi
    lat = np.arcsin(np.clip(-y, -1, 1))                      # + = up

    dark, light = (GOLD_DARK, GOLD) if gold else (RIND, RIND_LIGHT)
    wave = 0.16 * np.sin(lat * 11 + seed) + 0.09 * np.sin(lat * 23 + 2 * seed)
    stripe = np.cos((lon + wave * np.cos(lat)) * 9) * 0.5 + 0.5
    t = np.clip((stripe - 0.38) * 4, 0, 1)[..., None]
    col = np.array(dark) * t + np.array(light) * (1 - t)

    def put(mask, colour):
        col[mask] = colour

    if cracks:
        rnd = random.Random(seed)
        for _ in range(int(3 + cracks * 5)):
            a, b, s = rnd.uniform(-1.3, 1.3), rnd.uniform(-1, 1), rnd.uniform(-1.5, 1.5)
            line = np.abs((x - a * 0.7) - s * (y - b * 0.6) - 0.09 * np.sin(y * 19 + a * 9))
            put((line < 0.02 + 0.07 * cracks) & (np.abs(y - b * 0.4) < 0.35 + 0.5 * cracks), (255, 220, 120) if glow else FLESH)
    if hurt:
        rnd = random.Random(7)
        for i in range(hurt):                                # bites out of the rind: flesh and a drop of juice
            a, b = [(-0.62, 0.62), (0.66, 0.45), (-0.75, -0.25), (0.6, -0.5)][i]
            d = np.hypot(lon - a * 1.25, (lat - b) * 1.1) + 0.05 * np.sin(np.arctan2(lat - b, lon - a) * 7)
            put(d < 0.34, PITH)
            put(d < 0.27, FLESH)
            put((np.abs(lon - a * 1.25 - 0.05) < 0.07) & (lat < b) & (lat > b - rnd.uniform(0.5, 0.9)), FLESH_DARK)
    if mood:
        face = np.abs(lon) < 1.5
        # mouth: a cut in the rind that shows the flesh; the edges are the white of the rind, cut into teeth
        half = {"ouch": 0.36, "calm": 0.62}.get(mood, 0.86)
        gap = {"calm": 0.10, "ouch": 0.36, "dead": 0.10, "pain": 0.17}.get(mood, 0.12 + 0.42 * mouth)
        u = np.clip(lon / half, -1, 1)
        bend = {"grin": 0.24, "calm": 0.10, "angry": 0.04, "dead": -0.12, "pain": -0.14}.get(mood, 0.0)
        mid = -0.46 + bend * (u * u)
        open_ = gap * np.sqrt(1 - u * u)
        m = face & (np.abs(lon) < half) & (np.abs(lat - mid) < open_)
        put(face & (np.abs(lon) < half + 0.07) & (np.abs(lat - mid) < open_ + 0.075), INK)
        put(m, FLESH_DARK if mood != "calm" else INK)
        if mood in ("angry", "grin", "pain"):
            tooth = 0.13 + 0.10 * np.abs(((lon * 3.4) % 1) * 2 - 1)
            if mood == "pain":
                put(m & ((lon * 4.5) % 1 > 0.14), CREAM)     # clenched
            else:
                put(m & (open_ - np.abs(lat - mid) < tooth * (0.7 + mouth)), CREAM)
        # eyes
        for side in (-1, 1):
            ex, ey = side * 0.47, 0.20
            dx, dy = (lon - ex) / 0.31, (lat - ey) / 0.30
            eye = face & (dx * dx + dy * dy < 1)
            ring = face & (dx * dx + dy * dy < 1.35)
            if mood == "dead":
                put(ring & ((np.abs(dx - dy) < 0.36) | (np.abs(dx + dy) < 0.36)), INK)
                continue
            if mood in ("pain",):
                put(ring & (np.abs(dy - 0.55 * side * dx * -1) < 0.30), INK)
                continue
            put(ring, INK)
            put(eye, GOLD if glow else (255, 252, 240))
            p = np.hypot(lon - ex - look * 0.13, (lat - ey) * 1.0)
            put(eye & (p < (0.10 if mood == "ouch" else 0.155)), (190, 20, 30) if mood == "angry" and not gold else INK)
            if mood in ("angry", "grin"):                    # brows down towards the middle
                brow = ey + 0.16 + (lon - ex) * side * 0.62
                put(face & (np.abs(lon - ex) < 0.40) & (lat > brow - 0.07) & (lat < brow + 0.13), INK)
                put(eye & (lat > brow), INK)
            elif mood == "calm":
                put(ring & (lat > ey + 0.17), INK)
    light_ = 0.42 + 0.72 * np.clip(-0.45 * x - 0.6 * y + 0.72 * z, 0, 1)
    if glow:
        light_ = np.maximum(light_, 0.85)
    col = np.clip(col * light_[..., None] * 1.08, 0, 255)
    shine = np.exp(-(((x + 0.42) / 0.16) ** 2 + ((y + 0.62) / 0.10) ** 2))[..., None]
    col = col * (1 - 0.55 * shine) + 255 * 0.55 * shine
    out = np.dstack([col, inside * 255.0]).round().astype(np.uint8)
    return outlined(down(Image.fromarray(out, "RGBA")))


def stem(img, up=4):
    """The melon with a curly stem on top (the picture grows by `up` lines)."""
    w, h = img.size
    big = Image.new("RGBA", (w * SS, (h + up) * SS))
    d = ImageDraw.Draw(big)
    c, t = w * SS / 2, (up + 1.5) * SS
    d.line([(c, t), (c + SS * 0.3, t - up * SS * 0.6), (c + up * SS * 0.7, SS * 0.8)], fill=(120, 150, 60), width=int(SS * 1.8),
           joint="curve")
    out = down(big)
    out.alpha_composite(img, (0, up))
    return out


# ------------------------------------------------------------------------------------ slices
def half(w, h, seeds=5, cross=False, k=8):
    """Half a round slice, flat side up: rind below, flesh, seeds."""
    big = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(big)
    W, H = w * k, h * k
    for inset, c in ((0, RIND), (0.07, RIND_LIGHT), (0.12, PITH), (0.18, FLESH)):
        dx = inset * W / 2
        d.pieslice([dx, -H + inset * H, W - dx, H - inset * H], 0, 180, fill=c)
    for i in range(seeds):
        a = math.pi * (i + 1) / (seeds + 1)
        x, y = W / 2 + math.cos(a) * W * 0.27, math.sin(a) * H * 0.55
        r = W * 0.022 + k * 0.25
        d.ellipse([x - r, y - r * 1.5, x + r, y + r * 1.5], fill=SEED)
    if cross:
        s, t = H * 0.30, H * 0.13
        cx, cy = W / 2, H * 0.38
        d.rectangle([cx - s, cy - t, cx + s, cy + t], fill=(255, 255, 255))
        d.rectangle([cx - t, cy - s, cx + t, cy + s], fill=(255, 255, 255))
    return down(big, k)


def wedge(w, h, k=8):
    """A slice standing on its rind, point up."""
    big = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(big)
    W, H = w * k, h * k
    def tri(top, bottom, bow, c):
        s = W / 2 * (bottom - 0.02)
        d.polygon([(W / 2, top * H)] + [(W / 2 + s * t, (bottom + bow * (1 - t * t)) * H)
                                        for t in np.linspace(1, -1, 24)], fill=c)
    tri(0.0, 0.86, 0.14, RIND)
    tri(0.0, 0.78, 0.13, RIND_LIGHT)
    tri(0.0, 0.73, 0.12, PITH)
    tri(0.0, 0.66, 0.11, FLESH)
    for x, y in ((0.5, 0.34), (0.40, 0.56), (0.60, 0.56)):
        d.ellipse([x * W - k * .55, y * H - k * .8, x * W + k * .55, y * H + k * .8], fill=SEED)
    return down(big, k)


def splash(w, h, t, seed=3, k=4):
    """A melon that burst: t 0 (just now, hot) .. 1 (nearly gone). Juice, seeds and bits of rind fly out."""
    rnd = random.Random(seed)
    big = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(big)
    cx, cy, R = w * k / 2, h * k * 0.55, min(w, h) * k / 2
    if t < 0.75:
        for i, c in enumerate((FLESH_DARK, FLESH, (255, 150, 90), (255, 236, 170))):
            r = R * (0.95 - 0.24 * i) * (1 - t * 0.55 * (i + 1) / 2)
            if r > 2:
                pts = [(cx + math.cos(a) * r * q, cy + math.sin(a) * r * q * 0.92) for a, q in
                       ((2 * math.pi * j / 26, rnd.uniform(0.66, 1.05)) for j in range(26))]
                d.polygon(pts, fill=c)
    for i in range(46):
        a, q = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.45, 1.0) * (0.55 + 0.45 * t)
        x, y = cx + math.cos(a) * R * q, cy + math.sin(a) * R * q * 0.92 + R * 0.15 * t * t
        s = rnd.uniform(1.2, 3.0) * k * (1.05 - 0.55 * t)
        kind = i % 5
        if kind == 0:
            d.ellipse([x - s * .4, y - s * .6, x + s * .4, y + s * .6], fill=SEED)
        elif kind == 1:                                      # a bit of rind
            b = rnd.uniform(0, 360)
            d.pieslice([x - s * 1.5, y - s * 1.5, x + s * 1.5, y + s * 1.5], b, b + 75, fill=RIND)
            d.pieslice([x - s, y - s, x + s, y + s], b, b + 75, fill=PITH)
        else:
            d.ellipse([x - s * .7, y - s * .7, x + s * .7, y + s * .7], fill=(FLESH, FLESH_DARK, (255, 120, 130))[kind - 2])
    return down(big, k)


def remains(w, h, k=4):
    """What is left of a flying melon: two pieces of shell in a puddle."""
    big = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(big)
    W, H = w * k, h * k
    d.ellipse([0, H * 0.62, W - 1, H - 1], fill=FLESH_DARK)
    d.ellipse([W * 0.08, H * 0.68, W * 0.9, H * 0.94], fill=FLESH)
    for x, r, a in ((0.30, 0.44, 20), (0.70, 0.38, -25)):
        s = int(H * r * 2.1)
        p = half(max(8, s // k), max(5, s // k // 2 + 2), seeds=4).resize((s, s // 2 + 2 * k), Image.LANCZOS).rotate(a, expand=True)
        big.alpha_composite(p, (int(max(0, min(W - p.width, W * x - p.width / 2))), max(0, int(H * 0.86 - p.height))))
    return down(big, k)


def seed_shot(w, h, big=False, k=8):
    """The seed a flying melon spits, glowing."""
    im = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(im)
    W, H = w * k, h * k
    for i, c in enumerate((FLESH_DARK, FLESH, (255, 190, 170))):
        q = (0.02 if big else 0.08) + 0.10 * i
        d.ellipse([W * q, H * q, W * (1 - q), H * (1 - q)], fill=c)
    d.ellipse([W * .34, H * .26, W * .66, H * .74], fill=SEED)
    d.ellipse([W * .40, H * .34, W * .48, H * .46], fill=(120, 90, 80))
    return down(im, k)


# ------------------------------------------------------------------------------------ colours of existing pictures
def ramp(img, stops):
    """Recolour by brightness: stops = [(brightness 0-255, colour), ...]."""
    a = np.array(img.convert("RGBA"))
    lum = a[..., :3].max(-1).astype(np.float32)
    at = [s for s, _ in stops]
    for i in range(3):
        a[..., i] = np.interp(lum, at, [c[i] for _, c in stops]).round()
    return Image.fromarray(a, "RGBA")


# ------------------------------------------------------------------------------------ lettering and pages
def logo(w, h, font, word=("MEL", "M"), k=4):
    """MELOOM: the two Os are halves of a melon, cut open."""
    W, H = w * k, h * k
    im = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(im)
    size = 10
    def total(s):
        f = font(s)
        o = s * 0.80
        return f, o, d.textlength(word[0], font=f) + d.textlength(word[1], font=f) + 2 * o + s * 0.10
    while total(size + 2)[2] < W * 0.97 and (size + 2) * 0.80 < H * 0.90:
        size += 2
    f, o, tw = total(size)
    x, base = (W - tw) / 2, H * 0.92
    line = max(2, int(size * 0.055))

    def letters(s, x):
        box = d.textbbox((x, base), s, font=f, anchor="ls")
        mask = Image.new("L", (W, H))
        ImageDraw.Draw(mask).text((x, base), s, font=f, fill=255, anchor="ls")
        edge = Image.new("L", (W, H))
        ImageDraw.Draw(edge).text((x, base), s, font=f, fill=255, anchor="ls", stroke_width=line)
        im.paste(INK + (255,), (0, 0), edge)
        ys = np.linspace(0, 1, H)[:, None]
        t = np.clip((ys * H - box[1]) / max(1, box[3] - box[1]), 0, 1)
        g = np.array(LIME) * (1 - t) + np.array(RIND_LIGHT) * 0.62 * t + np.array((250, 255, 230)) * (0.35 * (t < 0.42))
        g = np.repeat(np.clip(g, 0, 255)[:, None, :], W, 1).astype(np.uint8)
        im.paste(Image.fromarray(g, "RGB"), (0, 0), mask)
        return x + d.textlength(s, font=f)
    x = letters(word[0], x) + size * 0.03
    for n in range(2):
        r = o / 2
        cx, cy = x + r, base - r * 0.90
        d.ellipse([cx - r - line * .3, cy - r - line * .3, cx + r + line * .3, cy + r + line * .3], fill=INK)
        for q, c in ((0.95, RIND), (0.84, RIND_LIGHT), (0.76, PITH), (0.67, FLESH)):
            d.ellipse([cx - r * q, cy - r * q, cx + r * q, cy + r * q], fill=c)
        for i in range(6):
            a = math.pi * 2 * i / 6 + (0.5 if n else 0)
            sx, sy, s = cx + math.cos(a) * r * 0.42, cy + math.sin(a) * r * 0.42, r * 0.075
            d.ellipse([sx - s, sy - s * 1.4, sx + s, sy + s * 1.4], fill=SEED)
        x += o
    letters(word[1], x + size * 0.04)
    return down(im, k)


def backdrop(w=320, h=200, rays=True, k=2):
    """Dark green with soft rays, like the pedal's boot screens."""
    y, x = np.mgrid[0:h * k, 0:w * k].astype(np.float32)
    cx, cy = w * k * 0.5, h * k * 0.62
    a = np.arctan2(y - cy, x - cx)
    r = np.hypot(x - cx, y - cy) / (w * k * 0.6)
    t = np.clip(1.1 - r, 0, 1)
    if rays:
        t = t * (0.62 + 0.38 * (np.sin(a * 14) > 0))
    col = np.array(INK) * (1 - t[..., None]) + np.array((46, 104, 62)) * t[..., None]
    rgba = np.dstack([col, np.full(t.shape, 255.0)]).astype(np.uint8)
    return down(Image.fromarray(rgba, "RGBA"), k)


def text(img, xy, s, font, fill, anchor="ls", shadow=True):
    """Small lettering straight at the final size (sharper than scaling it down)."""
    d = ImageDraw.Draw(img)
    if shadow:
        d.text((xy[0] + 1, xy[1] + 1), s, font=font, fill=INK + (255,), anchor=anchor)
    d.text(xy, s, font=font, fill=tuple(fill) + (255,), anchor=anchor)


def title(fonts, phase, version):
    im = backdrop()
    rnd = random.Random(5)
    for x, y, s, a in ((26, 96, 40, 28), (282, 84, 44, -24), (54, 158, 46, -14), (268, 160, 50, 16)):
        p = half(s, s // 2, seeds=5).rotate(a + rnd.uniform(-4, 4), expand=True, resample=Image.BICUBIC)
        im.alpha_composite(p, (int(x - p.width / 2), int(y - p.height / 2)))
    hero = stem(ball(98, 92, mood="angry", mouth=0.75, seed=2), up=9)
    im.alpha_composite(hero, (111, 74))
    im.alpha_composite(logo(*LOGO, fonts["logo"]), LOGO_AT)
    text(im, (160, 80), phase, fonts["head"], CREAM, "ms")
    text(im, (6, 195), "Based on Freedoom", fonts["small"], LIME)
    text(im, (314, 195), version, fonts["small"], LIME, "rs")
    return im


def page(fonts, heading, rows, foot="", x2=132, step=14, top=52):
    """A help page: rows of (what, does)."""
    im = backdrop(rays=False)
    im.alpha_composite(half(52, 26, seeds=5).rotate(-14, expand=True, resample=Image.BICUBIC), (262, 2))
    text(im, (12, 27), heading, fonts["head"], LIME)
    ImageDraw.Draw(im).line([(12, 34), (250, 34)], fill=RIND_LIGHT + (255,))
    for i, row in enumerate(rows):
        y = top + i * step
        if len(row) == 1:
            text(im, (12, y), row[0], fonts["bold"], AMBER)
        else:
            text(im, (12, y), row[0], fonts["bold"], CREAM)
            text(im, (x2, y), row[1], fonts["body"], CREAM)
    if foot:
        text(im, (12, 194), foot, fonts["small"], LIME)
    return im


def tiles(w=320, h=200):
    """The page behind the score screen: small dim slices on dark green."""
    im = backdrop(w, h, rays=False)
    p = half(26, 13, seeds=4)
    for j in range(6):
        for i in range(8):
            q = p.rotate(-20 if (i + j) % 2 else 20, expand=True, resample=Image.BICUBIC)
            im.alpha_composite(q, (int(i * 42 + (21 if j % 2 else 0) - 8), int(j * 36 + 4)))
    a = np.array(im)
    a[..., :3] = (a[..., :3] * 0.38 + np.array(INK) * 0.3).astype(np.uint8)
    return Image.fromarray(a, "RGBA")
