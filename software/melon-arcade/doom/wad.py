"""Doom WAD files: read, change lumps, write; and Doom's picture format (columns of palette pixels) <-> PIL."""
import struct

import numpy as np
from PIL import Image


class Wad:
    """The lumps in their order. Names are not unique (THINGS, LINEDEFS, ...): get / replace use the last one, as Doom does."""

    def __init__(self, data):
        self.kind, n, at = struct.unpack_from("<4sii", data)
        if self.kind not in (b"IWAD", b"PWAD"):
            raise ValueError("not a WAD file")
        self.lumps = []
        for i in range(n):
            pos, size, name = struct.unpack_from("<ii8s", data, at + 16 * i)
            self.lumps.append([name.split(b"\0")[0].decode("ascii", "replace").upper(), data[pos:pos + size]])

    def _find(self, name):
        for i in range(len(self.lumps) - 1, -1, -1):
            if self.lumps[i][0] == name:
                return i
        return None

    def names(self, prefix=""):
        return [n for n, _ in self.lumps if n.startswith(prefix)]

    def has(self, name):
        return self._find(name) is not None

    def get(self, name):
        i = self._find(name)
        if i is None:
            raise KeyError(name)
        return self.lumps[i][1]

    def replace(self, name, data):
        i = self._find(name)
        if i is None:
            raise KeyError(name)
        self.lumps[i][1] = bytes(data)

    def add(self, name, data):
        self.lumps.append([name, bytes(data)])

    def bytes(self):
        out, table, at = bytearray(12), bytearray(), {}
        for name, data in self.lumps:
            if data not in at:                       # the same picture twice is stored once
                at[data] = len(out)
                out += data
                out += bytes(-len(out) % 4)
            table += struct.pack("<ii8s", at[data], len(data), name.encode("ascii"))
        struct.pack_into("<4sii", out, 0, self.kind, len(self.lumps), len(out))
        return bytes(out + table)


class Palette:
    """PLAYPAL's first palette, and the nearest palette entry for any colour."""

    def __init__(self, playpal):
        self.rgb = np.frombuffer(playpal[:768], dtype=np.uint8).reshape(256, 3)
        c = np.stack(np.meshgrid(*[np.arange(32) * 255 // 31] * 3, indexing="ij"), -1).reshape(-1, 1, 3)
        d = (c - self.rgb[None].astype(np.int32)) ** 2 @ np.array([3, 5, 2])      # green counts most for the eye
        self.lut = d.argmin(1).astype(np.uint8)      # 5 bits per colour -> palette entry

    def index(self, rgb):
        """(..., 3) uint8 -> palette entries."""
        c = rgb.astype(np.int32) >> 3
        return self.lut[c[..., 0] << 10 | c[..., 1] << 5 | c[..., 2]]


def size(patch):
    """(width, height, left offset, top offset)."""
    return struct.unpack_from("<hhhh", patch)


def decode(patch, pal):
    """A picture lump -> RGBA image."""
    w, h, _, _ = size(patch)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    for x, at in enumerate(struct.unpack_from(f"<{w}i", patch, 8)):
        while patch[at] != 255:
            top, n = patch[at], patch[at + 1]
            n = min(n, h - top)
            out[top:top + n, x, :3] = pal.rgb[np.frombuffer(patch, np.uint8, n, at + 3)]
            out[top:top + n, x, 3] = 255
            at += patch[at + 1] + 4
    return Image.fromarray(out, "RGBA")


def encode(img, pal, offset=(0, 0)):
    """RGBA image (half transparent or more = hole) -> picture lump."""
    a = np.asarray(img.convert("RGBA"))
    h, w = a.shape[:2]
    if h > 254:
        raise ValueError("pictures are at most 254 lines high")
    idx, solid = pal.index(a[..., :3]), a[..., 3] >= 128
    cols, body = [], bytearray()
    for x in range(w):
        cols.append(8 + 4 * w + len(body))
        y = 0
        while y < h:
            if not solid[y, x]:
                y += 1
                continue
            end = y
            while end < h and solid[end, x] and end - y < 128:
                end += 1
            px = idx[y:end, x].tobytes()
            body += bytes((y, len(px), px[0])) + px + px[-1:]
            y = end
        body.append(255)
    return struct.pack("<hhhh", w, h, *offset) + struct.pack(f"<{w}i", *cols) + bytes(body)
