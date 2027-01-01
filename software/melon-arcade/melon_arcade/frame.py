"""The arcade's picture, handed to melon-display through shared memory (melon-display owns the LCD).

File /dev/shm/melon-arcade.fb: a 16-byte header (b"MLFB", sequence number, width, height) and a 320x240
frame of big-endian RGB565 pixels (the LCD's own format). melon-display, in "external" mode, sends the
frame to the LCD whenever the sequence number changes. Writing never waits for the LCD.
"""
import mmap
import os
import struct

import numpy as np

W, H = 320, 240
HEADER = struct.Struct("<4sIHH4x")
MAGIC = b"MLFB"
PATH = "/dev/shm/melon-arcade.fb"
SIZE = HEADER.size + W * H * 2
TALL_ROWS = np.arange(H) * 200 // H               # which of 200 lines each LCD line shows


def rgb565(hexcolour):
    h = hexcolour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def from_image(img):
    """PIL RGB image (320x240) -> uint16 RGB565 array."""
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    return ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)


def to_image(px):
    """uint16 RGB565 array -> PIL RGB image (for the in-game menu and previews)."""
    from PIL import Image
    px = px.astype(np.uint32)
    rgb = np.stack([((px >> 11) & 0x1F) * 255 // 31, ((px >> 5) & 0x3F) * 255 // 63, (px & 0x1F) * 255 // 31], -1)
    return Image.fromarray(rgb.astype(np.uint8), "RGB")


class FrameOut:
    def __init__(self, path=PATH):
        self.path = path
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            os.ftruncate(fd, SIZE)
            self.mm = mmap.mmap(fd, SIZE)
        finally:
            os.close(fd)
        self.seq = 0
        self.canvas = np.zeros((H, W), dtype=np.uint16)
        self.border = 0

    def show(self, px):
        """A full 320x240 uint16 RGB565 array."""
        self.mm[HEADER.size:] = px.astype(">u2").tobytes()
        self.seq = (self.seq + 1) & 0xFFFFFFFF
        self.mm[:HEADER.size] = HEADER.pack(MAGIC, self.seq, W, H)

    def show_tall(self, px, w, h):
        """A 320x200 picture for a 4:3 screen (Doom): stretched to all 240 lines, its real shape."""
        if (w, h) != (W, 200):
            return self.show_game(px, w, h)
        self.last = px[TALL_ROWS]
        self.show(self.last)

    def show_game(self, px, w, h):
        """A game picture: centred 1:1 on the border colour (wider / taller modes are halved)."""
        if w > W:
            px, w = px[:, ::2], (w + 1) // 2
        if h > H:
            px, h = px[::2], (h + 1) // 2
        c = self.canvas
        c.fill(self.border)
        x0, y0 = (W - w) // 2, (H - h) // 2
        c[y0:y0 + h, x0:x0 + w] = px[:h, :w]
        self.last = c
        self.show(c)

    def close(self):
        try:
            self.mm.close()
        except Exception:
            pass
