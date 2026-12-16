"""Pictures made by another program (Melon Arcade) shown on the LCD, which stays owned by melon-display.

The program writes 320x240 big-endian RGB565 frames into a shared-memory file (header b"MLFB", sequence
number, width, height); in "external" mode melon-display sends each new frame to the LCD as it is.
If the file is missing or not a frame, nothing happens (the normal screens come back on the next update).
"""
import mmap
import os
import struct

import numpy as np

HEADER = struct.Struct("<4sIHH4x")
W, H = 320, 240


class External:
    """Opens the frame file lazily: the program may take a moment to start and create it."""

    def __init__(self, path):
        self.path = path
        self.mm = None
        self.seq = None

    def _open(self):
        try:
            if os.path.getsize(self.path) < HEADER.size + W * H * 2:
                return False
            fd = os.open(self.path, os.O_RDONLY)
        except OSError:
            return False
        try:
            self.mm = mmap.mmap(fd, HEADER.size + W * H * 2, prot=mmap.PROT_READ)
        except (OSError, ValueError):
            return False
        finally:
            os.close(fd)
        return True

    def poll(self):
        """The newest frame (bytes), or None when it hasn't changed (or isn't there yet)."""
        if self.mm is None and not self._open():
            return None
        magic, seq, w, h = HEADER.unpack_from(self.mm)
        if magic != b"MLFB" or (w, h) != (W, H) or seq == self.seq:
            return None
        self.seq = seq
        return self.mm[HEADER.size:HEADER.size + W * H * 2]

    def close(self):
        try:
            if self.mm is not None:
                self.mm.close()
        except Exception:
            pass


def flipped(data):
    """The frame turned 180° (screen mounted the other way up)."""
    return np.frombuffer(data, dtype=">u2").reshape(H, W)[::-1, ::-1].tobytes()


def to_image(data):
    """Big-endian RGB565 bytes -> PIL RGB image (for outputs without a raw path, e.g. the framebuffer)."""
    from PIL import Image
    px = np.frombuffer(data, dtype=">u2").reshape(H, W).astype(np.uint32)
    rgb = np.stack([((px >> 11) & 0x1F) * 255 // 31, ((px >> 5) & 0x3F) * 255 // 63, (px & 0x1F) * 255 // 31], -1)
    return Image.fromarray(rgb.astype(np.uint8), "RGB")
