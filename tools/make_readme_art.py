#!/usr/bin/env python3
"""Pictures for the Melon Pedal README (docs/images/readme/).

    python3 tools/make_readme_art.py --studiofx ../melon-studiofx --fonts ../melon_plugins/branding/fonts

--studiofx  a melon-studiofx checkout: its banner gives the background, mascot and "melon" wordmark
            (read from the working tree, else from origin/next).
--fonts     folder with Fredoka-Variable.ttf and BarlowSemiCondensed-*.ttf (the Melon branding fonts).
            Without it, the closest installed fonts are used (Poppins, Roboto Condensed, DejaVu).

Needs Pillow (with WebP), numpy and scipy.
"""
import argparse, io, os, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scipy import ndimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "images", "readme")

# Melon tokens (same as the StudioFX GUI)
NIGHT, RIND_DARK, SURFACE, SURFACE2, LINE = "#0F2016", "#1E3A2B", "#173022", "#21402F", "#2E4A39"
CREAM, SAGE, DIM, LEAF, RIND, FLESH, AMBER = "#F4FBE9", "#93AC9A", "#6F8C79", "#7FD68A", "#4CB35A", "#FF5D73", "#FFB547"
PANEL = "#132A1E"
BG = (14, 32, 22)

FONT_DIR = None
FALLBACK = {
    "fredoka": ["/usr/share/fonts/truetype/google-fonts/Poppins-SemiBold.ttf",
                "/usr/share/fonts/truetype/google-fonts/Poppins-Medium.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "barlow": ["/usr/share/fonts/truetype/google-fonts/ofl/roboto/Roboto[wdth,wght].ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"],
}


def font(kind, px, weight=600):
    if FONT_DIR:
        name = "Fredoka-Variable.ttf" if kind == "fredoka" else {
            500: "BarlowSemiCondensed-Medium.ttf", 600: "BarlowSemiCondensed-SemiBold.ttf",
            700: "BarlowSemiCondensed-Bold.ttf"}[weight]
        p = os.path.join(FONT_DIR, name)
        if os.path.exists(p):
            f = ImageFont.truetype(p, px)
            if kind == "fredoka":
                try: f.set_variation_by_axes([weight])
                except Exception: pass
            return f
    for p in FALLBACK[kind]:
        if os.path.exists(p):
            f = ImageFont.truetype(p, px)
            if "Roboto[" in p:
                try: f.set_variation_by_axes([{500: 500, 600: 600, 700: 700}[weight], 75])  # wght, wdth
                except Exception: pass
            return f
    return ImageFont.load_default(px)


def spaced(d, xy, text, f, fill, track):
    """Draw text with letter spacing; returns end x."""
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + track
    return x - track


def spaced_len(d, text, f, track):
    return sum(d.textlength(c, font=f) for c in text) + track * (len(text) - 1)


def rounded_mask(size, r):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), r, fill=255)
    return m


def save(im, name, q=88):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    im.save(p, "WEBP", quality=q, method=6)
    print("wrote", os.path.relpath(p, ROOT), im.size)


def studiofx_banner(path):
    p = os.path.join(path, "docs", "images", "banner.webp")
    if os.path.exists(p):
        return Image.open(p).convert("RGBA")
    data = subprocess.check_output(["git", "-C", path, "show", "origin/next:docs/images/banner.webp"])
    return Image.open(io.BytesIO(data)).convert("RGBA")


# ---------------------------------------------------------------- banner
def banner(src):
    im = src.copy()
    a = np.asarray(im).astype(np.float32)
    # erase subtitle + tagline (x 1040..2300, y 425..655): rebuild the background from clean rows
    x0, x1, y0, y1 = 1040, 2300, 425, 655
    top = np.median(a[410:419, x0:x1, :3], axis=0)
    bot = np.median(a[690:722, x0:x1, :3], axis=0)
    for y in range(y0, y1):
        t = (y - 414) / (706 - 414)
        a[y, x0:x1, :3] = top * (1 - t) + bot * t
    # dot grid back (rows 480 / 580 at x = 140 mod 200, row 400 / 660 at 40 mod 200)
    spr = np.asarray(src).astype(np.float32)[392:409, 2232:2249, :3] - np.array(BG, np.float32)
    for yy, off in ((480, 140), (580, 40)):
        for xx in range(off, 2560, 200):
            if x0 + 10 <= xx <= x1 - 10:
                a[yy - 8:yy + 9, xx - 8:xx + 9, :3] += spr
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(im)
    f = font("fredoka", 62, 600)
    spaced(d, (1052, 436), "PEDAL", f, LEAF, 46)
    ft = font("barlow", 54, 500)
    x, y = 1053, 572
    parts = [("A Raspberry Pi in a stompbox = a ", "#C9DCCB"), ("Melon", FLESH), (" multi-FX", "#C9DCCB")]
    for txt, col in parts:
        d.text((x, y), txt, font=ft, fill=col)
        x += d.textlength(txt, font=ft)
    return im


# ---------------------------------------------------------------- chain diagram
def block(d, x, y, w, h, cat, name, accent, s):
    d.rounded_rectangle((x, y, x + w, y + h), 26 * s, fill=SURFACE2, outline=LINE, width=int(4 * s))
    d.rounded_rectangle((x, y, x + 18 * s, y + h), 12 * s, fill=accent)
    d.rectangle((x + 10 * s, y + 3 * s, x + 20 * s, y + h - 3 * s), fill=SURFACE2)
    d.rectangle((x + 8 * s, y + 4 * s, x + 12 * s, y + h - 4 * s), fill=accent)
    spaced(d, (x + 40 * s, y + 24 * s), cat, font("barlow", int(22 * s), 600), SAGE, 4 * s)
    d.text((x + 40 * s, y + 52 * s), name, font=font("fredoka", int(36 * s), 600), fill=CREAM)


def port(d, x, y, w, h, top, bottom, s):
    d.rounded_rectangle((x, y, x + w, y + h), 24 * s, fill=SURFACE, outline=RIND, width=int(5 * s))
    ft, fb = font("barlow", int(22 * s), 600), font("fredoka", int(36 * s), 600)
    tw = spaced_len(d, top, ft, 3 * s)
    spaced(d, (x + (w - tw) / 2, y + 26 * s), top, ft, SAGE, 3 * s)
    bw = d.textlength(bottom, font=fb)
    d.text((x + (w - bw) / 2, y + 54 * s), bottom, font=fb, fill=CREAM)


def chain_diagram():
    s = 1.0
    W, H = 2400, 1040
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), 36, fill=NIGHT)
    ph, pt = font("fredoka", 30, 600), font("barlow", 28, 500)

    def panel(y, h, title, sub):
        d.rounded_rectangle((60, y, W - 60, y + h), 28, fill=PANEL, outline=LINE, width=3)
        e = spaced(d, (100, y + 32), title, font("barlow", 28, 700), LEAF, 5)
        d.text((e + 22, y + 30), sub, font=pt, fill="#B9CDBC")

    # panel 1: the default chain, two rows
    panel(56, 560, "THE CHAIN", "up to 10 blocks · each new block lands at its category's place")
    bw, bh, gap = 304, 120, 44
    pw = 108
    row1 = [("GATE", "Gates of Doom", RIND), ("PITCH · SYNTH", "Shifter", RIND), ("DYNAMICS", "Comp", RIND),
            ("DRIVE", "Dirt", FLESH), ("AMP", "NAM", FLESH)]
    row2 = [("CAB", "Cab", FLESH), ("MOD", "MultiMod", RIND), ("DELAY", "Delay 2290", RIND),
            ("REVERB", "Reverberare", RIND), ("EQ", "Pro EQ", RIND)]
    y1, y2 = 156, 410
    total = pw + gap + 5 * bw + 4 * gap
    x = (W - total - gap - pw) // 2 + 20
    wire = lambda ax, ay, bx: d.line((ax, ay, bx, ay), fill=RIND, width=7)
    port(d, x, y1 + (bh - 120) // 2, pw, 120, "IN", "1", s)
    xs = []
    cx = x + pw + gap
    for i, (c, n, acc) in enumerate(row1):
        wire(cx - gap, y1 + bh // 2, cx)
        block(d, cx, y1, bw, bh, c, n, acc, s)
        xs.append(cx)
        cx += bw + gap
    # turn down to row 2 (right side) and run right-to-left? keep left-to-right: wrap line
    right = xs[-1] + bw
    left = xs[0]
    ymid = (y1 + bh + y2) // 2
    d.line((right, y1 + bh // 2, right + 40, y1 + bh // 2), fill=RIND, width=7)
    d.arc((right + 40 - 36, y1 + bh // 2, right + 40 + 36, y1 + bh // 2 + 72), 270, 360, fill=RIND, width=7)
    d.line((right + 76, y1 + bh // 2 + 36, right + 76, ymid - 36), fill=RIND, width=7)
    d.arc((right + 40 - 36, ymid - 72, right + 40 + 36, ymid), 0, 90, fill=RIND, width=7)
    d.line((left - 40, ymid, right + 40, ymid), fill=RIND, width=7)
    d.arc((left - 40 - 36, ymid, left - 40 + 36, ymid + 72), 180, 270, fill=RIND, width=7)
    d.line((left - 76, ymid + 36, left - 76, y2 + bh // 2 - 36), fill=RIND, width=7)
    d.arc((left - 40 - 36, y2 + bh // 2 - 72, left - 40 + 36, y2 + bh // 2), 90, 180, fill=RIND, width=7)
    d.line((left - 40, y2 + bh // 2, left, y2 + bh // 2), fill=RIND, width=7)
    cx = left
    for i, (c, n, acc) in enumerate(row2):
        if i:
            wire(cx - gap, y2 + bh // 2, cx)
        block(d, cx, y2, bw, bh, c, n, acc, s)
        cx += bw + gap
    wire(cx - gap, y2 + bh // 2, cx)
    port(d, cx, y2, pw, 120, "OUT", "L+R", s)
    # numbers under the blocks

    # panel 2: split output
    y = 660
    panel(y, 324, "SPLIT OUTPUT", "optional · a setting of the pedal's outputs, not of the preset")
    yc = y + 176
    bx = 120
    d.rounded_rectangle((bx, yc - 60, bx + 420, yc + 60), 26, fill=SURFACE2, outline=LINE, width=4)
    spaced(d, (bx + 36, yc - 36), "YOUR CHAIN", font("barlow", 22, 600), SAGE, 4)
    d.text((bx + 36, yc - 8), "blocks 1 … n", font=font("fredoka", 36, 600), fill=CREAM)
    jx = bx + 420 + 70
    d.line((bx + 420, yc, jx, yc), fill=RIND, width=7)
    yl, yr = yc - 64, yc + 64 + 10
    d.line((jx, yl, jx, yr), fill=RIND, width=7)
    d.ellipse((jx - 12, yc - 12, jx + 12, yc + 12), fill=RIND)
    # left branch -> OUT L
    ox = 2100
    d.line((jx, yl, ox, yl), fill=RIND, width=7)
    d.text((jx + 60, yl + 16), "no cab sim, ready for a guitar amp", font=pt, fill="#B9CDBC")
    # right branch -> Cab -> OUT R
    cbx = jx + 360
    d.line((jx, yr, cbx, yr), fill=RIND, width=7)
    block(d, cbx, yr - 60, 304, 120, "CAB", "Melon Cab", FLESH, s)
    d.line((cbx + 304, yr, ox, yr), fill=RIND, width=7)
    d.text((cbx + 304 + 60, yr + 16), "full rig with the cab, for the desk, FRFR or headphones", font=pt, fill="#B9CDBC")
    port(d, ox, yl - 60, 150, 120, "OUT", "L", s)
    port(d, ox, yr - 60, 150, 120, "OUT", "R", s)
    return im


# ---------------------------------------------------------------- renders and LCD shots
def framed_render(path, box, out_w):
    im = Image.open(path).convert("RGB").crop(box)
    h = round(out_w * im.height / im.width)
    im = im.resize((out_w, h), Image.LANCZOS).convert("RGBA")
    im.putalpha(rounded_mask(im.size, 28))
    return im


def product_renders():
    """Hero and version pictures, cropped from the product renders in docs/images/renders/ (2000 x 1333)."""
    src = os.path.join(ROOT, "docs", "images", "renders")
    save(framed_render(os.path.join(src, "melon-v1.webp"), (190, 240, 2000, 1200), 1600), "render-hero-v1.webp")
    save(framed_render(os.path.join(src, "melon-v1.webp"), (280, 180, 2000, 1327), 960), "render-v1.webp")
    save(framed_render(os.path.join(src, "melon-v2.webp"), (0, 50, 1845, 1280), 960), "render-v2.webp")
    save(framed_render(os.path.join(src, "melon-v3.webp"), (170, 175, 1790, 1255), 960), "render-v3.webp")


def lcd(path, scale=3):
    shot = Image.open(path).convert("RGB")
    shot = shot.resize((shot.width * scale, shot.height * scale), Image.LANCZOS)
    pad, r = 26, 34
    W, H = shot.width + 2 * pad, shot.height + 2 * pad
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), r, fill="#0A120D", outline=LINE, width=4)
    m = rounded_mask(shot.size, 10)
    im.paste(shot, (pad, pad), m)
    return im


def main():
    global FONT_DIR, OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--studiofx", default=os.path.join(os.path.dirname(ROOT), "melon-studiofx"))
    ap.add_argument("--fonts", default=os.path.join(os.path.dirname(ROOT), "melon_plugins", "branding", "fonts"))
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--renders-only", action="store_true", help="only the product render crops (no checkouts needed)")
    a = ap.parse_args()
    FONT_DIR = a.fonts if os.path.isdir(a.fonts) else None
    OUT = a.out
    if a.renders_only:
        product_renders()
        return
    if not FONT_DIR:
        print("Melon fonts not found: using the closest installed fonts")
    save(banner(studiofx_banner(a.studiofx)), "banner.webp")
    save(chain_diagram(), "signal-chain.webp")
    product_renders()
    prev = os.path.join(ROOT, "software", "melon-display", "preview")
    for n in ("chain", "popup", "eq", "tuner-intune"):
        save(lcd(os.path.join(prev, n + ".png")), "lcd-%s.webp" % n.split("-")[0])


if __name__ == "__main__":
    main()
