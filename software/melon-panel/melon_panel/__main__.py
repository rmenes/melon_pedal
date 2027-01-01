"""melon-panel: keeps the ESP32 screen in step with the pedal.

    python3 -m melon_panel                  # service: pedal state from UDP 127.0.0.1:5601, screen on USB
    python3 -m melon_panel --check          # is the screen there, on which socket, and how good is the cable?
    python3 -m melon_panel --demo           # moving knobs without the pedal software
"""
import argparse
import json
import math
import os
import select
import signal
import socket
import sys
import time

from . import link as usb
from .state import State

PORT = 5601                     # melon-pedald sends here what it sends to melon-display on 5600
PROTO = 1                       # version of the messages; the screen tells its own in its hello
MIN_GAP = 1 / 40                # at most 40 updates a second
STATE_FILE = os.path.join(os.environ.get("RUNTIME_DIRECTORY", ""), "state.json")


def log(s):
    print(f"melon-panel: {s}", flush=True)


class Panel:
    """One screen: connects, reconnects, and sends what changed."""

    def __init__(self, state, pattern=usb.PATTERN):
        self.state, self.pattern = state, pattern
        self.link, self.next_try, self.turn = None, 0.0, 0
        self.next_ping = self.next_send = 0.0
        self.ready = False
        self.failed = None              # last problem logged, so that a missing screen doesn't fill the log

    def note(self, s):
        if s != self.failed:
            log(s)
            self.failed = s

    def drop(self, why):
        self.note(why)
        self.link.close()
        self.link, self.ready = None, False
        self.next_try = time.monotonic() + 1.0

    def connect(self):
        self.next_try = time.monotonic() + 1.0
        ports = usb.find(self.pattern)
        if not ports:
            return self.note("no screen on USB, looking for it")
        self.turn += 1                  # several boards of this kind: try one after the other
        path = ports[self.turn % len(ports)]
        try:
            self.link = usb.Link(path)
        except Exception as e:
            return self.note(f"{path}: {e}")
        self.next_ping = 0.0

    def step(self):
        """Do what is due now."""
        now = time.monotonic()
        if self.link is None:
            if now >= self.next_try:
                self.connect()
            if self.link is None:
                return
        ln = self.link
        try:
            for m in ln.read():
                if m.get("t") == "hello" and m.get("panel") == "melon":   # it started, or lost track
                    self.failed = None
                    if not self.ready:
                        log(f"screen connected (program {m.get('fw')}, {usb.describe(ln.path)})")
                        if m.get("proto") != PROTO:
                            log("the screen's program is from another version: flash the current one")
                    self.ready = True
                    self.state.forget()
            if ln.dead():
                return self.drop(f"{ln.path}: no answer" + ("" if ln.panel else
                                                              " (is the Melon Panel program on the board?)"))
            if now >= self.next_ping:
                ln.send({"t": "ping"} if self.ready else {"t": "hello"})
                self.next_ping = now + 1.0
            if self.ready and now >= self.next_send and not ln.out:
                msgs = self.state.pending()
                for m in msgs:
                    ln.send(m)
                if msgs:
                    self.next_send = now + MIN_GAP
            ln.flush()
        except OSError as e:
            self.drop(f"screen disconnected ({e.strerror or e})")

    def wait(self, sock=None):
        """Sleep until something comes in, or for a moment."""
        r, w, t = [sock] if sock else [], [], 0.25
        if self.link is not None:
            r.append(self.link.fd)
            if self.link.out:
                w.append(self.link.fd)
            if self.ready:
                t = max(0.0, min(t, self.next_send - time.monotonic())) or 0.25
        return select.select(r, w, [], t)[0]


def load_state(state):
    """After a restart of this service: the last state, until the pedal sends a new one."""
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
        if isinstance(d, dict):
            state.st = d
    except (OSError, ValueError):
        pass


def save_state(state):
    if os.path.dirname(STATE_FILE):
        try:
            with open(STATE_FILE, "w") as f:
                json.dump(state.st, f)
        except (OSError, TypeError, ValueError):
            pass


def serve(panel, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    sock.setblocking(False)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    load_state(panel.state)
    log(f"listening on udp://127.0.0.1:{port}")
    try:
        while True:
            try:
                while True:
                    data = sock.recv(65535)
                    try:
                        m = json.loads(data)
                        if isinstance(m, dict):
                            panel.state.apply(m)
                    except Exception as e:           # one bad message must not stop the screen
                        log(f"bad message ({e!r}): {data[:120]!r}")
            except BlockingIOError:
                pass
            try:
                panel.step()
            except Exception as e:                   # a state that can't be shown
                log(f"can't show the state: {e!r}")
                time.sleep(0.5)
            panel.wait(sock)
    finally:
        save_state(panel.state)


def demo(panel):
    t0 = time.monotonic()
    p = [{"label": "Drive", "value": 62, "min": 0, "max": 100, "unit": "%"},
         {"label": "Tone", "value": 4800, "min": 200, "max": 10000, "unit": "Hz", "log": True},
         {"label": "Level", "value": -3, "min": -24, "max": 12, "unit": "dB"},
         {"label": "Mode", "value": 1, "kind": "enum", "options": ["Sym", "Asym", "Fuzz"]}]
    panel.state.apply({"op": "update", "screen": "play", "bank": "DEMO", "page": 1, "pages": 2, "midi": True,
                       "preset": {"number": "03", "name": "Crunch Lead", "edited": True}, "plugin": "Melon Drive",
                       "params": p})
    while True:
        t = time.monotonic() - t0
        k = int(t / 3) % 4
        x = 0.5 - 0.5 * math.cos(t * 2 * math.pi / 3)
        v = (100 * x, 200 * 50 ** x, -24 + 36 * x, round(2 * x))[k]
        panel.state.apply({"op": "param", "index": k, "value": v})
        panel.step()
        panel.wait()
        time.sleep(0.02)


def check(pattern, seconds=10.0):
    """Finds the screen and measures the cable: 200 questions a second, every answer counted."""
    ports = usb.find(pattern)
    if not ports:
        print("No screen found on USB.")
        print("Look at the cable (it must carry data, not only power), then run: lsusb   (303a:1001 is the screen)")
        return 1
    for path in ports:
        try:
            ln = usb.Link(path)
        except OSError as e:
            print(f"{path}: {e.strerror}")
            continue
        print(f"Found an ESP32-S3 on {usb.describe(path)}")
        try:
            asked = 0.0
            while ln.panel is None and not ln.dead():
                if time.monotonic() - asked > 1:
                    ln.send({"t": "hello"})
                    asked = time.monotonic()
                ln.flush()
                select.select([ln.fd], [], [], 0.1)
                ln.read()
            if ln.panel is None:
                print("It does not answer: the Melon Panel program is not on it, or an older one.")
                continue
            print(f"Melon Panel program {ln.panel.get('fw')}. Testing the cable for {seconds:.0f} s ...")
            sent, n, start, last = {}, 0, time.monotonic(), 0.0
            times, pad = [], "x" * 200
            while (now := time.monotonic()) < start + seconds + 1:
                if now < start + seconds and now - last >= 0.005:
                    n += 1
                    sent[n], last = now, now
                    ln.send({"t": "ping", "n": n, "pad": pad})
                ln.flush()
                select.select([ln.fd], [], [], 0.002)
                for m in ln.read():
                    if m.get("t") == "pong" and m.get("n") in sent:
                        times.append(time.monotonic() - sent.pop(m["n"]))
            lost = len(sent)
            times.sort()
            if times:
                print(f"{n} messages, {lost} lost, answer after {1000 * times[len(times) // 2]:.1f} ms "
                      f"(slowest {1000 * times[-1]:.1f} ms)")
            print("The link is good." if times and not lost else "The link is NOT good: try another cable or socket.")
            return 0 if times and not lost else 1
        except OSError as e:
            print(f"The connection broke: {e.strerror or e}")
            return 1
        finally:
            ln.close()
    return 1


def main():
    ap = argparse.ArgumentParser(prog="melon_panel", description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=PORT, help="UDP port for the pedal's state")
    ap.add_argument("--device", default=usb.PATTERN, help="serial device of the screen (default: found by itself)")
    ap.add_argument("--flip", action="store_true", help="turn the picture by 180 degrees")
    ap.add_argument("--light", type=int, default=100, metavar="PERCENT", help="brightness, 5-100")
    ap.add_argument("--check", action="store_true", help="find the screen and test the cable")
    ap.add_argument("--demo", action="store_true", help="moving knobs without the pedal")
    a = ap.parse_args()
    if a.check:
        sys.exit(check(a.device))
    panel = Panel(State(flip=a.flip, light=max(5, min(100, a.light))), a.device)
    try:
        demo(panel) if a.demo else serve(panel, a.port)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
