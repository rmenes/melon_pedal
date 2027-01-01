"""USB link to the screen: finds it, opens it, sends and reads JSON lines. Linux, standard library only."""
import errno
import glob
import json
import os
import termios
import time
import tty

# the ESP32-S3's own USB serial port (the same name for every ESP32-S3: the "hello" tells if it is our screen)
PATTERN = "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_*"
HELLO_TIMEOUT = 8.0             # a screen that restarts needs about 2 s
SILENCE = 5.0                   # no answer for this long: open it again
MAX_QUEUE = 65536


def find(pattern=PATTERN):
    return sorted(glob.glob(pattern))


def describe(path):
    """Which USB socket of the Pi the screen is on, for --check."""
    dev = os.path.realpath(f"/sys/class/tty/{os.path.basename(os.path.realpath(path))}/device")
    while dev not in ("/", "") and not os.path.exists(os.path.join(dev, "busnum")):
        dev = os.path.dirname(dev)
    if "/usb" not in dev:
        return "unknown socket"
    # the Pi 4's USB-A sockets hang on a PCI controller, its USB-C socket on the chip's own "fe980000.usb"
    if "fe980000.usb" in dev or "dwc2" in dev:
        return "the Pi's USB-C socket (host mode)"
    return "a USB-A socket" if "pci" in dev else "USB " + os.path.basename(dev)


class Link:
    def __init__(self, path):
        self.path = path
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            tty.setraw(self.fd)
            a = termios.tcgetattr(self.fd)
            a[2] = (a[2] | termios.CLOCAL | termios.CREAD) & ~termios.HUPCL   # closing must not restart the board
            termios.tcsetattr(self.fd, termios.TCSANOW, a)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except (OSError, termios.error):
            os.close(self.fd)
            raise
        self.out = b"\n"                 # ends a half line left from before
        self.inp = b""
        self.panel = None                # its hello, once it came
        self.opened = self.heard = time.monotonic()

    def send(self, msg):
        self.out += json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        if len(self.out) > MAX_QUEUE:
            raise OSError(errno.ETIMEDOUT, "the screen takes no data")

    def flush(self):
        try:
            while self.out:
                self.out = self.out[os.write(self.fd, self.out):]
        except BlockingIOError:
            pass

    def read(self):
        """Messages that came in. Raises OSError when the cable is pulled."""
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return []
        if not data:
            raise OSError(errno.EIO, "the screen is gone")
        *lines, self.inp = (self.inp + data).split(b"\n")
        self.inp = self.inp[-4096:]
        out = []
        for ln in lines:                 # the chip's start-up text comes this way too: not JSON, skipped
            try:
                m = json.loads(ln)
            except ValueError:
                continue
            if isinstance(m, dict):
                self.heard = time.monotonic()
                if m.get("t") == "hello" and m.get("panel") == "melon":
                    self.panel = m
                out.append(m)
        return out

    def dead(self):
        now = time.monotonic()
        return now - self.heard > (SILENCE if self.panel else HELLO_TIMEOUT)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass
