"""Player process: plays a WAV take (once or in a loop) into the pedal's outputs, on command.

    python3 -m melon_pedald.play_worker [--name melon_play]

Started and fed by player.Player (its own process, like rec_worker, so its audio callback never competes
with the controller). Needs python3-jack-client and numpy (both already used by the pedal).

Commands, one per line on stdin (stdin closed = quit):
    ports system:playback_1 system:playback_2    connect the outputs there (1 or 2 ports)
    load /path/take-0003.wav                      read the file into memory (answers "loaded <seconds> <channels>")
    play once | play loop                         start from the top (answers "playing")
    stop                                          fade out (answers "stopped")
    gain -6                                       level in dB (smooth)
    unload                                        forget the file
Answers / events on stdout: "ready <rate>", "loaded ...", "playing", "stopped", "ended" (a one-shot reached
its end), "error <text>".

- The file is read whole into memory as float32 (5 minutes at most: about 115 MB in stereo), resampled to the
  JACK rate when it differs, so the footswitch starts it at once (the next JACK period).
- Mono files play on both outputs; stereo files on one output are mixed to mono.
- Starts, stops and the loop point are faded (a few ms) so they never click.
- The outputs are connected straight to the sound card's playback ports: JACK adds them to the chain's sound,
  after melon-mix (not changed by bypass, presets, scenes or the preset level). The recorder follows what feeds
  the playback ports, so a take recorded while the player plays has the loop in it (layering).
"""
import argparse
import collections
import queue
import struct
import sys
import threading

import numpy as np

MAX_SECONDS = 300               # longer files: only the start is played (memory on the Pi)
EDGE_MS = 3.0                   # fade baked into the file's start and end (clean loop point, no click)
RAMP_MS = 8.0                   # start / stop / gain change
FORMAT_PCM, FORMAT_FLOAT, FORMAT_EXT = 1, 3, 0xFFFE


class WavError(ValueError):
    pass


def read_wav(path, max_seconds=MAX_SECONDS):
    """-> (rate, float32 array (frames, channels), cut). PCM 8/16/24/32-bit and float 32/64, also
    WAVE_FORMAT_EXTENSIBLE (Python's wave module refuses float files). cut = the file was longer than max."""
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            raise WavError("not a WAV file")
        fmt = None
        while True:
            ch = f.read(8)
            if len(ch) < 8:
                raise WavError("no audio data in the file")
            cid, size = ch[:4], struct.unpack("<I", ch[4:])[0]
            if cid == b"fmt ":
                body = f.read(size)
                if len(body) < 16:
                    raise WavError("bad WAV header")
                tag, nch, rate, _, _, bits = struct.unpack("<HHIIHH", body[:16])
                if tag == FORMAT_EXT and len(body) >= 26:
                    tag = struct.unpack("<H", body[24:26])[0]
                fmt = (tag, nch, rate, bits)
                if size % 2:
                    f.read(1)
            elif cid == b"data":
                if fmt is None:
                    raise WavError("bad WAV header (data before fmt)")
                tag, nch, rate, bits = fmt
                if nch < 1 or rate < 1:
                    raise WavError("bad WAV header")
                width = bits // 8
                frame = width * nch
                if size == 0 or size == 0xFFFFFFFF:     # a take cut by a power loss before its header was written
                    size = 1 << 62
                want = min(size // frame if frame else 0, int(max_seconds * rate) + 1)
                raw = f.read(want * frame)
                n = len(raw) // frame
                cut = n > max_seconds * rate
                n = min(n, int(max_seconds * rate))
                raw = raw[:n * frame]
                break
            else:
                f.seek(size + (size % 2), 1)
    if n == 0:
        raise WavError("the file is empty")
    if tag == FORMAT_FLOAT and bits in (32, 64):
        x = np.frombuffer(raw, dtype="<f4" if bits == 32 else "<f8").astype(np.float32)
    elif tag == FORMAT_PCM and bits == 8:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif tag == FORMAT_PCM and bits == 16:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif tag == FORMAT_PCM and bits == 24:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float32) / 8388608.0
    elif tag == FORMAT_PCM and bits == 32:
        x = (np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0).astype(np.float32)
    else:
        raise WavError(f"unsupported WAV format ({'float' if tag == FORMAT_FLOAT else 'PCM'} {bits} bit)")
    return rate, np.ascontiguousarray(x.reshape(n, nch)), cut


def prepare(x, rate, jack_rate, outputs, edge_ms=EDGE_MS):
    """The file's samples as the player plays them: (frames, outputs) at the JACK rate, edges faded."""
    if rate != jack_rate:
        n = max(1, int(round(len(x) * jack_rate / rate)))
        t = np.arange(n) * (rate / jack_rate)
        src = np.arange(len(x))
        x = np.stack([np.interp(t, src, x[:, c]) for c in range(x.shape[1])], axis=1).astype(np.float32)
    ch = x.shape[1]
    if outputs == 1:
        y = x.mean(axis=1, keepdims=True) if ch > 1 else x[:, :1]
    elif ch == 1:
        y = np.repeat(x, outputs, axis=1)
    else:
        y = x[:, :outputs]
        if y.shape[1] < outputs:
            y = np.concatenate([y, y[:, -1:].repeat(outputs - y.shape[1], axis=1)], axis=1)
    y = np.array(y, dtype=np.float32, order="C")
    e = min(int(jack_rate * edge_ms / 1000.0), len(y) // 2)
    if e > 0:
        ramp = np.linspace(0.0, 1.0, e, endpoint=False, dtype=np.float32)[:, None]
        y[:e] *= ramp
        y[-e:] *= ramp[::-1]
    return y


class Voice:
    """What the JACK callback plays. Commands come from the main thread through a deque (thread-safe
    append / popleft); the callback is the only one that touches the playing state."""

    def __init__(self, rate):
        self.rate = rate
        self.cmds = collections.deque()
        self.buf = None              # (frames, outputs) float32
        self.pos = 0
        self.playing = False
        self.loop = False
        self.gain = 0.0              # current (linear), ramps toward target
        self.target = 0.0
        self.level = 1.0             # from "gain <dB>"
        self.step = 1.0 / max(1.0, rate * RAMP_MS / 1000.0)
        self.events = collections.deque()      # "ended" / "stopped" for the main thread

    def render(self, frames, nout):
        """-> (frames, nout) float32 block (or None = silence)."""
        while self.cmds:
            c = self.cmds.popleft()
            if c[0] == "buf":
                self.buf, self.pos, self.playing, self.gain = c[1], 0, False, 0.0
            elif c[0] == "play":
                self.loop, self.pos, self.playing, self.gain, self.target = c[1], 0, True, 0.0, self.level
            elif c[0] == "stop":
                self.target = 0.0
            elif c[0] == "level":
                self.level = c[1]
                if self.playing and self.target > 0:
                    self.target = c[1]
        b = self.buf
        if not self.playing or b is None or b.shape[1] != nout:
            return None
        n = len(b)
        if self.loop:
            idx = (self.pos + np.arange(frames)) % n
            out = b[idx]
            self.pos = (self.pos + frames) % n
        else:
            end = min(self.pos + frames, n)
            out = np.zeros((frames, nout), dtype=np.float32)
            out[:end - self.pos] = b[self.pos:end]
            self.pos = end
        g0 = self.gain
        if g0 != self.target:
            g1 = g0 + max(-self.step * frames, min(self.step * frames, self.target - g0))
            out = out * np.linspace(g0, g1, frames, endpoint=False, dtype=np.float32)[:, None]
            self.gain = g1
        elif g0 != 1.0:
            out = out * np.float32(g0)
        if self.target == 0.0 and self.gain == 0.0:
            self.playing = False
            self.pos = 0
            self.events.append("stopped")
        elif not self.loop and self.pos >= n:
            self.playing = False
            self.pos = 0
            self.events.append("ended")
        return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="play_worker")
    ap.add_argument("--name", default="melon_play")
    a = ap.parse_args(argv)

    import jack
    client = jack.Client(a.name, no_start_server=True)
    outs = [client.outports.register(f"out_{i + 1}") for i in range(2)]
    voice = Voice(client.samplerate)
    gone = []
    targets = []                   # playback ports the outputs are connected to
    lines = queue.Queue()

    def say(text):
        print(text, flush=True)

    @client.set_process_callback
    def process(frames):
        nout = max(1, len(targets))
        block = voice.render(frames, nout)
        for i, p in enumerate(outs):
            buf = p.get_array()
            if block is None or i >= nout:
                buf.fill(0.0)
            else:
                buf[:] = block[:, i]

    @client.set_shutdown_callback
    def shutdown(status, reason):
        gone.append(reason)
        lines.put(None)

    def read_stdin():
        for line in sys.stdin:
            lines.put(line)
        lines.put(None)                # the controller went away: quit

    def connect(ports):
        for p in outs:
            for q in client.get_all_connections(p):
                try:
                    client.disconnect(p, q)
                except jack.JackError:
                    pass
        for p, q in zip(outs, ports):
            try:
                client.connect(p, q)
            except jack.JackError as e:
                say(f"error cannot connect to {q}: {e}")

    path = None
    loaded = False
    with client:
        say(f"ready {client.samplerate}")
        threading.Thread(target=read_stdin, daemon=True).start()
        while True:
            try:
                line = lines.get(timeout=0.05)
            except queue.Empty:
                line = ""
            while voice.events:
                say(voice.events.popleft())
            if line is None:
                break
            cmd, _, arg = line.strip().partition(" ")
            if not cmd:
                continue
            try:
                if cmd == "ports":
                    new = arg.split()[:2]
                    again = loaded and len(new) != max(1, len(targets))
                    targets[:] = new
                    connect(targets)
                    if again:                         # the take again, for the new number of outputs
                        loaded = _load(voice, path, max(1, len(targets)), say)
                elif cmd == "load":
                    path = arg
                    loaded = _load(voice, path, max(1, len(targets)), say)
                elif cmd == "unload":
                    path, loaded = None, False
                    voice.cmds.append(("buf", None))
                elif cmd == "play":
                    if not loaded:
                        say("error no file loaded")
                        continue
                    voice.cmds.append(("play", arg.strip() == "loop"))
                    say("playing")
                elif cmd == "stop":
                    voice.cmds.append(("stop",))
                elif cmd == "gain":
                    voice.cmds.append(("level", float(10 ** (max(-60.0, min(12.0, float(arg))) / 20.0))))
                else:
                    say(f"error unknown command {cmd}")
            except Exception as e:            # bad file, bad number: report, keep running
                say(f"error {e}")
    if gone:
        say(f"error JACK went away: {gone[0]}")
        return 1
    return 0


def _load(voice, path, nout, say):
    try:
        rate, x, cut = read_wav(path)
    except (OSError, WavError) as e:
        voice.cmds.append(("buf", None))
        say(f"error {e}")
        return False
    y = prepare(x, rate, voice.rate, nout)
    voice.cmds.append(("buf", y))
    say(f"loaded {len(y) / voice.rate:.2f} {x.shape[1]}{' cut' if cut else ''}")
    return True


if __name__ == "__main__":
    sys.exit(main())
