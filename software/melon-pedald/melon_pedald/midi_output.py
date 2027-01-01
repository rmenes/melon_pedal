"""MIDI OUT: passes what the controllers send on to the next pedals (MIDI thru, in software).

Controller (Bluetooth or USB) -> Melon Pedal -> MIDI OUT -> next pedal -> ...

With a pedal channel set (hardware.py "midi_ch") the pedal acts on that channel only and sends every other channel on,
unchanged. With "any" it acts on all of them and sends all of them on. The pedal never sends messages of its own.
Notes, aftertouch, Control / Program Changes, pitch bend, clock, start / stop / continue and song position / select pass;
system exclusive and active sensing don't.

The output (hardware.py "midi_out"):
  ""            off (the default)
  "usb:<name>"  a USB MIDI interface (or any sound card with a MIDI output), by its ALSA name
  "jack"        the MIDI OUT jack of V2: UART3 at 31 250 baud (dtoverlay=uart3 in /boot/firmware/config.txt)

Messages are written from the thread that reads the controllers (tee()), not from the one that acts on them: a preset
that takes a moment to load doesn't hold up the pedals behind this one.
"""
import fcntl
import glob
import os
import queue
import re
import select
import struct
import termios
import threading
import time

PROC = "/proc/asound"
DEV = "/dev/snd"
SYS_TTY = "/sys/class/tty"
UART3 = "fe201600.serial"       # the Pi 4's UART3 (GPIO 4 / 5): its ttyAMA number depends on the kernel
JACK = "jack"
USB = "usb:"
RETRY = 2.0                     # seconds before a missing output is tried again
WRITE_WAIT = 0.2                # seconds a blocked output may hold the reader; then the message is dropped

LINE = re.compile(r"^\s*(?:\d+:\d+\s+)?([A-Z][A-Za-z ]*?)(?:\s{2,}(.*))?$")
CHANNEL = {"Note off": 0x80, "Note on": 0x90, "Polyphonic aftertouch": 0xA0, "Control change": 0xB0,
           "Program change": 0xC0, "Channel aftertouch": 0xD0, "Pitch bend": 0xE0}
REALTIME = {"Clock": 0xF8, "Start": 0xFA, "Continue": 0xFB, "Stop": 0xFC}


def encode(line):
    """One aseqdump line -> (channel 1-16 or None for a message without one, MIDI bytes), or None."""
    m = LINE.match(line.rstrip())
    if not m:
        return None
    what, rest = m.group(1), m.group(2) or ""
    if what in REALTIME and not rest:
        return None, bytes([REALTIME[what]])
    n = [int(x) for x in re.findall(r"-?\d+", rest)]
    if what == "Song position pointer" and len(n) == 1 and 0 <= n[0] < 16384:
        return None, bytes([0xF2, n[0] & 127, n[0] >> 7])
    if what == "Song select" and len(n) == 1 and 0 <= n[0] < 128:
        return None, bytes([0xF3, n[0]])
    status = CHANNEL.get(what)
    if status is None or not n or not 0 <= n[0] < 16:
        return None
    ch, data = n[0], n[1:]
    if what == "Pitch bend" and len(data) == 1:
        v = data[0] + 8192
        data = [v & 127, v >> 7] if 0 <= v < 16384 else []
    elif what == "Note off" and len(data) == 1:          # aseqdump shows "note on, velocity 0" like this
        data = [data[0], 0]
    if len(data) != (1 if status in (0xC0, 0xD0) else 2) or not all(0 <= d < 128 for d in data):
        return None
    return ch + 1, bytes([status | ch, *data])


def usb_outputs():
    """{name: device file} of the sound cards' MIDI outputs."""
    found = {}
    for path in sorted(glob.glob(f"{PROC}/card*/midi*")):
        m = re.search(r"card(\d+)/midi(\d+)$", path)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if m and re.search(r"^Output \d", text, re.M):
            name = text.splitlines()[0].strip() or f"MIDI {m.group(1)}"
            found.setdefault(name, f"{DEV}/midiC{m.group(1)}D{m.group(2)}")
    return found


def jack_device():
    """The serial port of V2's MIDI OUT jack, or None when UART3 is not switched on."""
    for path in sorted(glob.glob(f"{SYS_TTY}/ttyAMA*")):
        if UART3 in os.path.realpath(path):
            return "/dev/" + os.path.basename(path)
    return None


def set_midi_baud(fd):
    """Raw 8N1 at 31 250 baud. Not one of termios' speeds: Linux takes it through termios2 (BOTHER)."""
    size = 44                                            # 4 x uint, line, cc[19], 2 x uint (ispeed, ospeed)
    tcgets2, tcsets2, bother, cbaud = 0x802C542A, 0x402C542B, 0o010000, 0o010017
    t = list(struct.unpack("4IB19s2I", fcntl.ioctl(fd, tcgets2, bytes(size))))
    t[0] = t[1] = t[3] = 0                               # no input / output processing, no line editing or echo
    t[2] &= ~(cbaud | cbaud << 16 | termios.CSIZE | termios.PARENB | termios.CSTOPB | 0o20000000000)   # CRTSCTS
    t[2] |= bother | termios.CS8 | termios.CLOCAL
    t[6] = t[7] = 31250
    fcntl.ioctl(fd, tcsets2, struct.pack("4IB19s2I", *t))


class MidiOut:
    def __init__(self, channel=lambda: 0):
        self.channel = channel          # () -> the pedal's own channel, 0 = any
        self.target = ""
        self.why = ""                   # why nothing is sent though an output is chosen
        self.fd = None
        self._retry = 0.0
        self._lock = threading.Lock()

    def options(self):
        """[(id, name)] to choose from: off, the jack (when its serial port is on), USB, and the one chosen now."""
        opts = [("", "Off")]
        if jack_device() or self.target == JACK:
            opts.append((JACK, "MIDI OUT jack"))
        names = list(usb_outputs())
        if self.target.startswith(USB) and self.target[len(USB):] not in names:
            names.append(self.target[len(USB):])
        return opts + [(USB + n, n) for n in names]

    def select(self, target):
        with self._lock:
            self._close()
            self.target, self.why, self._retry = target or "", "", 0.0
            self._open()

    def status(self):
        """{"out", "outs", "out_ok", "out_why"} for the apps. An output plugged in since is opened."""
        with self._lock:
            self._open()
            return {"out": self.target, "outs": [[i, n] for i, n in self.options()],
                    "out_ok": self.fd is not None, "out_why": self.why}

    def forward(self, line):
        """Send one aseqdump line on, unless it is for this pedal. True = sent."""
        if not self.target:
            return False
        msg = encode(line)
        if msg is None:
            return False
        ch, data = msg
        own = self.channel()
        if own and ch == own:
            return False
        with self._lock:
            return self._open() and self._write(data)

    def tee(self, lines):
        """Yield the (source, line) pairs of `lines`, each one already sent on by a thread of its own."""
        q = queue.SimpleQueue()

        def run():
            try:
                for src, line in lines:
                    try:
                        self.forward(line)
                    except Exception as e:               # never lose the controllers over the output
                        print(f"! MIDI OUT: {e!r}")
                    q.put((src, line))
            except Exception as e:
                print(f"! MIDI input: {e!r}")
            finally:
                q.put(None)
        threading.Thread(target=run, daemon=True, name="midi-read").start()
        while (item := q.get()) is not None:
            yield item

    def close(self):
        with self._lock:
            self._close()

    # ---------------------------------------------------------------- under the lock
    def _open(self):
        if self.fd is not None:
            return True
        if not self.target or time.monotonic() < self._retry:
            return False
        self._retry = time.monotonic() + RETRY
        jack = self.target == JACK
        path = jack_device() if jack else usb_outputs().get(self.target[len(USB):])
        why, fd = "", None
        if path is None:
            why = ("The MIDI OUT jack needs dtoverlay=uart3 in config.txt" if jack
                   else f"{self.target[len(USB):]} is not plugged in")
        else:
            try:
                fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOCTTY)
                if jack:
                    set_midi_baud(fd)
            except OSError as e:
                if fd is not None:
                    os.close(fd)
                    fd = None
                why = f"Can't open the MIDI output: {e.strerror}"
        if why and why != self.why:
            print(f"! MIDI OUT: {why}")
        self.fd, self.why = fd, why
        if fd is not None:
            print(f"MIDI OUT: {'jack' if jack else self.target[len(USB):]} ({path})")
        return fd is not None

    def _write(self, data):
        end = time.monotonic() + WRITE_WAIT
        try:
            while data:
                try:
                    data = data[os.write(self.fd, data):]
                except BlockingIOError:
                    if not select.select([], [self.fd], [], max(0.0, end - time.monotonic()))[1]:
                        print("! MIDI OUT: blocked, a message was dropped")
                        return False
            return True
        except OSError as e:                             # unplugged
            self._close()
            self.why = f"The MIDI output stopped: {e.strerror}"
            print(f"! MIDI OUT: {self.why}")
            return False

    def _close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
