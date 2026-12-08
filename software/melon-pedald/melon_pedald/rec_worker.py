"""Recorder process: records what feeds the given JACK ports into a WAV file, until SIGINT / SIGTERM.

    python3 -m melon_pedald.rec_worker [--bitdepth 24] --port system:playback_1 --port system:playback_2 take.wav

Started and stopped by recorder.Recorder (its own process, so its audio callback never competes with the
controller). Needs python3-jack-client and numpy (both already used by the pedal).

- Follows the routing: every 0.3 s it connects its inputs to whatever is connected to the target ports
  (system:playback_N are inputs of the sound card), so chain changes / bypass are recorded as heard.
- The JACK callback only copies samples into a lock-free ring buffer; this process' main thread converts
  and writes them. Python's wave module rewrites the WAV header after every write, so a take cut by a
  power loss is still a valid file up to the last block.
"""
import argparse
import signal
import sys
import threading
import time
import wave

import numpy as np

FOLLOW_SECONDS = 0.3


def to_pcm(block, bits):
    """float32 (frames, channels) -> little-endian PCM bytes, 16 or 24 bit."""
    x = np.clip(np.ascontiguousarray(block), -1.0, 1.0)   # the worker passes a transposed (strided) view
    if bits == 16:
        return (x * 32767.0).round().astype("<i2").tobytes()
    v = np.ascontiguousarray((x * 8388607.0).round().astype("<i4"))
    return v.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rec_worker")
    ap.add_argument("--port", action="append", required=True, help="JACK port to record (what feeds it)")
    ap.add_argument("--bitdepth", type=int, choices=(16, 24), default=24)
    ap.add_argument("--channels", type=int, default=0, help="ignored (one channel per --port)")
    ap.add_argument("--name", default="melon_rec")
    ap.add_argument("file")
    a = ap.parse_args(argv)

    import jack
    stop = threading.Event()
    gone = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    client = jack.Client(a.name, no_start_server=True)
    n = len(a.port)
    ins = [client.inports.register(f"in_{i + 1}") for i in range(n)]
    rate, bs = client.samplerate, client.blocksize
    rb = jack.RingBuffer(rate * n * 4 * 8)          # 8 s of float32 audio
    chunk = bs * n * 4
    lost = [0]

    @client.set_process_callback
    def process(frames):
        if frames != bs or rb.write_space < chunk:
            lost[0] += 1
            return
        for p in ins:
            rb.write(p.get_buffer())

    @client.set_shutdown_callback
    def shutdown(status, reason):
        gone.append(reason)
        stop.set()

    raw = open(a.file, "wb")
    wf = wave.open(raw, "wb")
    wf.setnchannels(n)
    wf.setsampwidth(a.bitdepth // 8)
    wf.setframerate(rate)

    def drain():
        wrote = False
        while rb.read_space >= chunk:
            data = rb.read(chunk)
            block = np.frombuffer(data, dtype=np.float32).reshape(n, bs).T     # (frames, channels)
            wf.writeframes(to_pcm(block, a.bitdepth))
            wrote = True
        if wrote:
            raw.flush()                   # data + rewritten header reach the disk (power loss keeps the take)

    def follow():
        for target, mine in zip(a.port, ins):
            try:
                want = {p.name for p in client.get_all_connections(target) if p.name != mine.name}
                have = {p.name for p in client.get_all_connections(mine)}
                for src in want - have:
                    client.connect(src, mine)
                for src in have - want:
                    client.disconnect(src, mine)
            except jack.JackError as e:
                print(f"rec: follow {target}: {e}", flush=True)

    print(f"rec: {a.file}, {n} ch, {rate} Hz, {a.bitdepth} bit, from {', '.join(a.port)}", flush=True)
    with client:
        follow()
        last = time.monotonic()
        while not stop.is_set():
            drain()
            if time.monotonic() - last >= FOLLOW_SECONDS:
                follow()
                last = time.monotonic()
            stop.wait(0.05)
        drain()
    wf.close()
    raw.close()
    if lost[0]:
        print(f"rec: {lost[0]} blocks lost (disk too slow?)", flush=True)
    if gone:
        print(f"rec: JACK went away: {gone[0]}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
