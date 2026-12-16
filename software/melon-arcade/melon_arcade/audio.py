"""Game sound into JACK, mixed with the guitar at the pedal's outputs.

A JACK client "melon-arcade" with two output ports, connected to the same playback ports the pedal uses.
JACK adds them up, so the guitar chain keeps playing. The process callback only copies from a lock-free
ring buffer (jack.RingBuffer, C code): it never waits for the emulator. Games run at their own sample rate
(SNES 32 kHz, ...); they are resampled to JACK's rate here.
Without JACK (or python3-jack-client) the games simply have no sound.
"""
import numpy as np

RING_SECONDS = 0.25


class Resampler:
    """Linear interpolation, keeping its phase between blocks."""

    def __init__(self, src, dst):
        self.ratio = float(src) / float(dst)       # input samples per output sample
        self.pos = 0.0                             # position of the next output sample in the input
        self.prev = np.zeros(2, dtype=np.float32)

    def __call__(self, x):
        """x: (n, 2) float32 -> (m, 2) float32."""
        if len(x) == 0:
            return x
        buf = np.vstack([self.prev[None, :], x])  # buf[0] = last sample of the previous block (time -1)
        n = len(x)
        t = np.arange(self.pos, n, self.ratio, dtype=np.float64)        # times in the new block
        self.pos = (t[-1] + self.ratio - n) if len(t) else self.pos - n
        idx = t                                    # one input sample late: both neighbours are always known
        i0 = np.floor(idx).astype(np.int64)
        frac = (idx - i0)[:, None].astype(np.float32)
        i1 = np.minimum(i0 + 1, n)
        out = buf[i0] * (1 - frac) + buf[i1] * frac
        self.prev = x[-1].astype(np.float32)
        return out.astype(np.float32)


class Sound:
    def __init__(self, playback=(), volume=0.5):
        self.volume = volume
        self.client = None
        self.rate = 48000
        self.res = None
        self.src_rate = None
        try:
            import jack
            self.client = jack.Client("melon-arcade", no_start_server=True)
        except Exception as e:
            print(f"arcade: no sound ({e.__class__.__name__}: {e})", flush=True)
            return
        c = self.client
        self.rate = c.samplerate
        self.ring = jack.RingBuffer(int(self.rate * RING_SECONDS) * 8)
        self.outs = [c.outports.register("out_1"), c.outports.register("out_2")]

        @c.set_process_callback
        def process(frames):
            l, r = self.outs[0].get_array(), self.outs[1].get_array()
            need = frames * 8
            if self.ring.read_space >= need:
                a = np.frombuffer(self.ring.read(need), dtype=np.float32).reshape(-1, 2)
                l[:] = a[:, 0]
                r[:] = a[:, 1]
            else:
                l.fill(0)
                r.fill(0)
        c.activate()
        ports = [p for p in playback if p] or ["system:playback_1", "system:playback_2"]
        for i, port in enumerate(self.outs):
            try:
                c.connect(port, ports[min(i, len(ports) - 1)])
            except Exception as e:
                print(f"arcade: could not connect {port.name} -> {ports[min(i, len(ports) - 1)]}: {e}", flush=True)

    @property
    def ok(self):
        return self.client is not None

    def buffered(self):
        """Seconds of sound waiting to be played (the emulator runs a frame whenever this gets low)."""
        if not self.ok:
            return 0.0
        return self.ring.read_space / 8 / self.rate

    def push(self, samples, rate):
        """int16 (n, 2) at `rate`."""
        if not self.ok or len(samples) == 0:
            return
        if self.res is None or rate != self.src_rate:
            self.res, self.src_rate = Resampler(rate, self.rate), rate
        x = self.res(samples.astype(np.float32) * (self.volume / 32768.0))
        data = x.astype(np.float32).tobytes()
        space = self.ring.write_space
        if len(data) > space:
            data = data[:space - space % 8]          # full: drop the newest (should not happen)
        self.ring.write(data)

    def clear(self):
        if self.ok:
            self.ring.read(self.ring.read_space)

    def close(self):
        if self.client is not None:
            try:
                self.client.deactivate()
                self.client.close()
            except Exception:
                pass
            self.client = None
