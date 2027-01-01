"""Talks to mod-host over its TCP command socket.

Start mod-host in socket mode first:   mod-host -n -p 5555
Every command is a text line ending in a NUL byte; mod-host answers
"resp <n>" (n >= 0 is OK, negative is an error code).

Multi-FX: every block of the chain is its own mod-host instance (and JACK client
effect_<n>). Instance numbers belong to the block, not to its position, so moving a
block only changes the JACK connections. `route()` connects the chain in series and
only adds / removes the connections that changed.

Synths (plugins with a MIDI input and no audio input) play the notes of the last block before them that
sends MIDI (Melon Monolithic Synthesis' MIDI Out); their sound joins the signal that passes by them.
"""
import socket
import threading
import time

MAX_INSTANCES = 22              # 2 x 10 chain blocks (a preset crossfade builds the new chain beside the old one)
                                # + the split-output cab + the footswitch tuner (chain.SPLIT_INST, TUNER_INST)
MIDI_SETTLE = 0.05              # s: time for a block's last note-off to reach the synth (a few JACK periods)


class ModHostError(RuntimeError):
    pass


def link_ports(srcs, dsts):
    """Which output feeds which input: 1 -> N fans out, N -> N pairs up, N -> 1 takes the first."""
    if not srcs or not dsts:
        return []
    return [(srcs[i] if i < len(srcs) else srcs[0], d) for i, d in enumerate(dsts)]


class ModHost:
    def __init__(self, host="127.0.0.1", port=5555, verbose=False):
        self.addr = (host, port)
        self.verbose = verbose
        self.sock = None
        self.instances = {}              # instance number -> plugin
        self.links = set()               # (output port, input port) made by route()
        self.midi_links = set()          # the ones of them that carry MIDI notes
        self.bypassed = set()            # instances that are bypassed
        self.lock = threading.Lock()     # the feedback thread also sends commands

    def connect(self, retries=10):
        for i in range(retries):
            try:
                self.sock = socket.create_connection(self.addr, timeout=10)
                return
            except OSError:
                time.sleep(0.5)
        raise ModHostError(
            f"cannot reach mod-host on {self.addr[0]}:{self.addr[1]} - is it running? (mod-host -n -p {self.addr[1]})")

    def cmd(self, text):
        with self.lock:
            return self._cmd(text)

    def _cmd(self, text):
        if self.verbose:
            print(f"  > {text}")
        self.sock.sendall(text.encode() + b"\0")
        buf = b""
        while not buf.endswith(b"\0"):
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ModHostError("mod-host closed the connection")
            buf += chunk
        reply = buf.rstrip(b"\0").decode(errors="replace").strip()
        parts = reply.split()
        try:
            code = int(parts[1]) if parts and parts[0] == "resp" else int(parts[0])
        except (IndexError, ValueError):
            raise ModHostError(f"unexpected reply to {text!r}: {reply!r}")
        if self.verbose:
            print(f"  < {reply}")
        return code

    # --- instances (one per block) ---
    def clear(self):
        """At start: remove whatever a previous controller left in mod-host (-3 = nothing there)."""
        for inst in range(MAX_INSTANCES):
            self.cmd(f"remove {inst}")
        self.instances.clear()
        self.links.clear()
        self.midi_links.clear()
        self.bypassed.clear()

    def add(self, inst, plugin):
        """Load `plugin` as instance `inst` (replacing what was there). Not connected yet: see route()."""
        self.remove(inst)
        code = self.cmd(f"add {plugin.uri} {inst}")
        if code < 0:
            raise ModHostError(f"mod-host could not load {plugin.name} (error {code})")
        self.instances[inst] = plugin
        for sym in getattr(plugin, "monitor", ()):     # its value comes back on the feedback port (output_set)
            self.cmd(f"monitor_output {inst} {sym}")

    def remove(self, inst):
        fx = f"effect_{inst}:"
        self._end_notes({l for l in self.midi_links if l[0].startswith(fx)})
        self.cmd(f"remove {inst}")       # -3 (no such instance) is fine; mod-host drops its connections
        self.instances.pop(inst, None)
        self.bypassed.discard(inst)
        self.links = {l for l in self.links if not (l[0].startswith(fx) or l[1].startswith(fx))}
        self.midi_links &= self.links

    def _end_notes(self, links):
        """MIDI links are about to go: end the note they carry, or the synth would play it forever. A block that is
        bypassed ends its notes (Monolithic Synthesis does; for others mod-host sends "all notes off").
        Returns the instances it bypassed."""
        insts = {int(a.split(":", 1)[0].rsplit("_", 1)[-1]) for a, _ in links} - self.bypassed
        if not insts:
            return insts
        for inst in sorted(insts):
            self.cmd(f"bypass {inst} 1")
        time.sleep(MIDI_SETTLE)
        return insts

    def unload(self):
        for inst in list(self.instances):
            self.remove(inst)

    def _path(self, insts, capture, playback, split=None, ring=()):
        """Links of one chain: capture -> instances in series -> playback (see route())."""
        want, prev, ringing = [], list(capture), []     # ringing: outputs that join the signal at the next stage
        for inst in insts:
            plugin = self.instances.get(inst)
            if plugin is None:
                continue
            fx = f"effect_{inst}"
            ins = [f"{fx}:{p}" for p in plugin.audio_in]
            outs = [f"{fx}:{p}" for p in plugin.audio_out]
            if inst in ring:
                # "let ring" (trails): not fed any more, its tail joins the dry signal into the next stage
                if outs:
                    ringing.append(outs)
                continue
            if plugin.is_synth:
                ringing.append(outs)            # played over MIDI (_midi_path), beside the signal
                continue
            want += link_ports(prev, ins)
            for r in ringing:
                want += link_ports(r, ins)
            ringing = []
            prev = outs or prev
        cab = self.instances.get(split) if split is not None else None
        if cab is not None and len(playback) >= 2 and cab.audio_in and cab.audio_out:
            fx = f"effect_{split}"
            want.append((prev[0], playback[0]))                                     # L: the chain
            want += link_ports(prev[:1], [f"{fx}:{p}" for p in cab.audio_in])      # chain (left) -> cab
            want.append((f"{fx}:{cab.audio_out[0]}", playback[1]))                  # R: chain + cab
            for r in ringing:
                want.append((r[0], playback[0]))
                want += link_ports(r[:1], [f"{fx}:{p}" for p in cab.audio_in])
        else:
            want += link_ports(prev, list(playback))
            for r in ringing:
                want += link_ports(r, list(playback))
        return want

    def _midi_path(self, insts):
        """MIDI links of one chain: every block that takes notes gets them from the last sender before it."""
        want, source = [], []
        for inst in insts:
            plugin = self.instances.get(inst)
            if plugin is None:
                continue
            want += link_ports(source, [f"effect_{inst}:{p}" for p in plugin.midi_in[:1]])
            source = [f"effect_{inst}:{p}" for p in plugin.midi_out[:1]] or source
        return want

    def route(self, insts, capture, playback, split=None, tap=None, mute=False, ring=(), extra=(), also=()):
        """Connect capture -> instance 1 -> instance 2 -> ... -> playback (no instances: dry).

        split: instance of a cab for the split output, or None. With it (and two or more outputs) the
        chain's left output goes to playback[0] only, and also through the split instance to playback[1]:
        Left = the chain as it is, Right = the chain + cab.

        tap: instance fed straight from the (first) input, its outputs left unconnected (the footswitch tuner).
        mute: nothing goes to the outputs (tuner: the chain keeps running, silent).
        ring: instances that "let ring" (delay / reverb switched off with trails): their input is not fed,
        their output still goes on, beside the dry signal that now goes around them.
        extra: links that are always made (melon-mix's outputs -> the real outputs, input -> its meter).
        also: more chains [(instances, outputs)], fed from the same capture (a preset crossfade: the old and
        the new chain play at the same time into the two sides of melon-mix)."""
        want = self._path(insts, capture, playback, split, ring)
        for more, outs in also:
            want += self._path(more, capture, outs)
        if mute:
            want = [l for l in want if l[1] not in playback and not any(l[1] in o for _, o in also)]
        tp = self.instances.get(tap) if tap is not None else None
        if tp is not None and capture and tp.audio_in:
            want += link_ports(list(capture)[:1], [f"effect_{tap}:{p}" for p in tp.audio_in])
        midi = set(self._midi_path(insts))
        for more, _ in also:
            midi |= set(self._midi_path(more))
        want = set(want) | set(extra) | midi
        ended = self._end_notes(self.midi_links - midi)
        for a, b in sorted(self.links - want):
            self.cmd(f"disconnect {a} {b}")
        for inst in sorted(ended):
            self.cmd(f"bypass {inst} 0")
        for a, b in sorted(want - self.links):
            code = self.cmd(f"connect {a} {b}")
            if code < 0:
                print(f"! connect {a} -> {b}: mod-host error {code}")
        self.links, self.midi_links = want, midi

    def set(self, inst, control, value):
        v = f"{value:.6g}"
        if control.kind == "param":
            return self.cmd(f"patch_set {inst} {control.key} {v}")
        return self.cmd(f"param_set {inst} {control.key} {v}")

    def set_path(self, inst, control, path):
        """Give a file parameter (atom:Path) its file; "" = no file."""
        if '"' in path:                 # mod-host can't take a quote inside a quoted argument
            print(f"! {path}: rename the file without quotes to use it")
            return -1
        return self.cmd(f'patch_set {inst} {control.key} "{path}"')

    def bypass(self, inst, on):
        (self.bypassed.add if on else self.bypassed.discard)(inst)
        return self.cmd(f"bypass {inst} {1 if on else 0}")


class Feedback:
    """Reads mod-host's feedback port (one NUL-terminated text message at a time).

    Used for values the plugin sends to the host, e.g. Melon Tuner's reading:
    "patch_set <instance> <parameter URI> <type> <value>" (older mod-host: no type),
    and monitored control output ports (Melon Player's "playing"): "output_set <instance> <symbol> <value>".
    Reconnects by itself when mod-host restarts. `on_patch(inst, uri, value)` runs in this thread.

    Flow control: after each batch mod-host sends "data_finish" and then waits for
    "output_data_ready" on the command port before it sends the next batch (as mod-ui does).
    `ready()` sends that command.
    """

    def __init__(self, on_patch, ready, host="127.0.0.1", port=5556, verbose=False):
        self.addr = (host, port)
        self.on_patch = on_patch
        self.ready = ready
        self.verbose = verbose
        self.connected = False

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="modhost-feedback").start()

    def _run(self):
        warned = False
        while True:
            try:
                with socket.create_connection(self.addr, timeout=5) as sock:
                    sock.settimeout(None)
                    self.connected, warned = True, False
                    print(f"mod-host feedback connected ({self.addr[1]})")
                    self._ready()
                    buf = b""
                    while True:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                        *msgs, buf = buf.split(b"\0")
                        for m in msgs:
                            self._message(m.decode(errors="replace").strip())
            except OSError as e:
                if not warned:
                    print(f"! mod-host feedback port {self.addr[1]} not reachable ({e}); retrying")
                    warned = True
            self.connected = False
            time.sleep(1)

    def _ready(self):
        try:
            code = self.ready()
        except Exception as e:
            print(f"! output_data_ready: {e!r}")
            return
        if isinstance(code, int) and code < 0 and not getattr(self, "_ready_warned", False):
            self._ready_warned = True
            print(f"! mod-host refused output_data_ready (error {code}): plugin values will stop after the first one")

    def _message(self, text):
        if text == "data_finish":
            return self._ready()
        parts = text.split()
        if self.verbose and parts and parts[0] != "patch_set":
            print(f"  [feedback] {text}")
        if len(parts) == 4 and parts[0] == "output_set":     # a monitored control output port (monitor_output)
            try:
                inst, value = int(parts[1]), float(parts[3])
            except ValueError:
                return
            try:
                self.on_patch(inst, parts[2], value)
            except Exception as e:
                print(f"! feedback handler: {e!r}")
            return
        if len(parts) >= 4 and parts[0] == "patch_set":
            try:
                inst, value = int(parts[1]), float(parts[-1])
            except ValueError:
                return
            try:
                self.on_patch(inst, parts[2], value)
            except Exception as e:          # never let the display kill the reader
                print(f"! feedback handler: {e!r}")


class FakeEngine(ModHost):
    """Prints commands instead of sending them (for testing without mod-host)."""

    def connect(self, retries=0):
        pass

    def cmd(self, text):
        print(f"  [mod-host] {text}")
        return 0
