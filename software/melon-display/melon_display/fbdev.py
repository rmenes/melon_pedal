"""Linux framebuffer output (HDMI / laptop screen) for melon-display, used by Melon StudioFX on x86.

Shows the same 320x240 pedal screens as the LCD, scaled up and centred on the monitor: sharp pixels at
whole steps (big monitors), smoothed in between (small screens such as a 480x320 SPI panel). Works with the framebuffer that every PC gets at boot (efifb / simpledrm / the GPU driver's
fbdev emulation), so no X11 or Wayland is needed.

    python3 -m melon_display --fb /dev/fb0            # service
    python3 -m melon_display --fb /dev/fb0 --demo     # fake knob moves
"""
import mmap
import os
import threading
import time

import numpy as np
from PIL import Image

BORDER = (0x0D, 0x16, 0x10)          # ui.GROUND, so the margins match the screen background


def _read(path):
    with open(path) as f:
        return f.read().strip()


class FrameBuffer:
    def __init__(self, dev="/dev/fb0", scale=0):
        """scale: 0 = largest that fits (whole steps from 2x up), else a fixed factor (may be fractional)."""
        sysd = os.path.join("/sys/class/graphics", os.path.basename(dev))
        self.bpp = int(_read(os.path.join(sysd, "bits_per_pixel")))
        if self.bpp not in (16, 24, 32):
            raise RuntimeError(f"{dev}: {self.bpp} bits per pixel is not supported")
        self.Bpp = self.bpp // 8
        self.stride = int(_read(os.path.join(sysd, "stride")))
        vw, vh = (int(v) for v in _read(os.path.join(sysd, "virtual_size")).split(","))
        # the visible mode can be smaller than the virtual size (double buffering)
        mode = ""
        try:
            mode = _read(os.path.join(sysd, "modes")).splitlines()[0]     # e.g. "U:1920x1080p-60"
        except (OSError, IndexError):
            pass
        try:
            mw, mh = (int(v) for v in mode.split(":")[1].split("p")[0].split("i")[0].split("x"))
            self.fw, self.fh = min(mw, vw), min(mh, vh)
        except (IndexError, ValueError):
            self.fw, self.fh = vw, vh
        self.width, self.height = 320, 240           # what the UI draws
        # fbtft SPI panels (fb_ili9486, ...) send every line that was written, and a full 480x320 frame
        # takes about 80 ms at 32 MHz: write only the lines that changed there. Their memory is normal RAM,
        # so it is cheap to read back (a PC's video memory isn't).
        try:
            self.spi = _read(os.path.join(sysd, "name")).startswith("fb_")
        except OSError:
            self.spi = False

        if scale <= 0:
            s = min(self.fw / 320, self.fh / 240)
            scale = int(s) if s >= 2 else s           # whole steps keep the pixel art sharp
        self.sw, self.sh = max(1, round(320 * scale)), max(1, round(240 * scale))
        # nearest-neighbour at e.g. 1.33x doubles only every third pixel: text and lines look broken
        self.resample = Image.NEAREST if float(scale).is_integer() else Image.LANCZOS
        self.x0, self.y0 = (self.fw - self.sw) // 2, (self.fh - self.sh) // 2

        self.fd = os.open(dev, os.O_RDWR)
        size = self.stride * vh
        self.mm = mmap.mmap(self.fd, size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
        self.mem = np.ndarray((vh, self.stride), dtype=np.uint8, buffer=self.mm)
        self._border = self._pack(np.full((1, self.fw, 3), BORDER, dtype=np.uint8))
        self._last = None
        self._lock = threading.Lock()
        self.clear()
        # The console wipes the screen when you switch to another terminal (Ctrl+Alt+F2) and back,
        # and melon-display only draws on changes: repaint the last frame twice a second.
        self._stop = threading.Event()
        threading.Thread(target=self._refresh, name="fb-refresh", daemon=True).start()

    def _pack(self, rgb):
        """H x W x 3 uint8 RGB -> H x (W * Bpp) bytes in the framebuffer's layout (little-endian)."""
        h, w, _ = rgb.shape
        if self.bpp == 32:                            # XRGB8888 -> bytes B, G, R, X
            out = np.empty((h, w, 4), dtype=np.uint8)
            out[..., 0], out[..., 1], out[..., 2], out[..., 3] = rgb[..., 2], rgb[..., 1], rgb[..., 0], 0xFF
        elif self.bpp == 24:
            out = rgb[..., ::-1].copy()
        else:                                         # RGB565, little-endian
            a = rgb.astype(np.uint16)
            out = (((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)).astype("<u2")
            out = out.view(np.uint8).reshape(h, w, 2)
        return out.reshape(h, w * self.Bpp)

    def clear(self):
        self.mem[:self.fh, :self.fw * self.Bpp] = self._border

    def _blit(self, px):
        b0 = self.x0 * self.Bpp
        if self.spi:
            want = np.repeat(self._border, self.fh, axis=0)      # with the margins: the console may write there
            want[self.y0:self.y0 + self.sh, b0:b0 + self.sw * self.Bpp] = px
            area = self.mem[:self.fh, :self.fw * self.Bpp]
            rows = np.flatnonzero((area != want).any(axis=1))
            if rows.size:
                area[rows] = want[rows]
        else:
            self.mem[self.y0:self.y0 + self.sh, b0:b0 + self.sw * self.Bpp] = px

    def _refresh(self):
        while not self._stop.wait(0.5):
            with self._lock:
                if self._last is not None:
                    if not self.spi:                  # clearing would send the whole panel again
                        self.clear()
                    self._blit(self._last)

    def show(self, img, x=0, y=0):
        """Push a full 320x240 PIL RGB frame (x, y kept for the LCD driver's signature)."""
        if img.size != (self.sw, self.sh):
            img = img.convert("RGB").resize((self.sw, self.sh), self.resample)
        px = self._pack(np.asarray(img.convert("RGB"), dtype=np.uint8))
        with self._lock:
            self._last = px
            self._blit(px)

    def close(self):
        self._stop.set()
        try:
            self.mm.close()
        finally:
            os.close(self.fd)
