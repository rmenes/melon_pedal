"""Every MIDI input at once: USB controllers (NexFoot…) and Bluetooth LE MIDI controllers.

BlueZ turns a connected BLE-MIDI controller (M-Vave Chocolate…) into an ALSA sequencer client named
after the device, so to the pedal it looks like any USB controller. This module lists the readable
ALSA sequencer ports (`aconnect -i`), runs one `aseqdump` on all of them and restarts it whenever a
controller appears or goes away (hot-plug, Bluetooth reconnects).

lines() yields (port name, aseqdump line); the port name tells the pedal which controller sent it
(the NexFoot's knob CCs, the MIDI map's "src" rules).
"""
import re
import shutil
import subprocess
import threading
import time

ACONNECT = "aconnect"
ASEQDUMP = "aseqdump"
POLL = 2.0                     # seconds between port checks
SKIP = re.compile(r"through|pipewire|a2j|jack|aseqdump|announce|timer", re.I)
CLIENT = re.compile(r"^client\s+(\d+):\s+'(.*?)'")
PORT = re.compile(r"^\s+(\d+)\s+'(.*?)'")
SOURCE = re.compile(r"^\s*(\d+):(\d+)\s")


def list_ports():
    """{"20:0": "Nexfoot MIDI", ...}: readable MIDI ports of real controllers, client name per port."""
    try:
        out = subprocess.run([ACONNECT, "-i"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    ports, client, cname = {}, None, ""
    for line in out.splitlines():
        m = CLIENT.match(line)
        if m:
            client, cname = int(m.group(1)), m.group(2).strip()
            continue
        m = PORT.match(line)
        if m and client is not None:
            if client in (0, 14) or SKIP.search(cname) or SKIP.search(m.group(2)):
                continue
            ports[f"{client}:{m.group(1)}"] = cname
    return ports


class MidiInput:
    def __init__(self, on_ports=None, poll=POLL):
        self.on_ports = on_ports         # callback(ports {addr: name}, new names, gone names) on every change
        self.poll = poll
        self.ports = {}
        self.proc = None

    def _report(self, ports):
        if ports != self.ports:
            gone = [n for a, n in self.ports.items() if a not in ports]
            new = [n for a, n in ports.items() if a not in self.ports]
            self.ports = dict(ports)
            for n in new:
                print(f"MIDI: {n} connected")
            for n in gone:
                print(f"MIDI: {n} disconnected")
            if self.on_ports:
                try:
                    self.on_ports(dict(ports), new, gone)
                except Exception as e:
                    print(f"! MIDI ports callback: {e!r}")

    def lines(self):
        """(port name, line) for every event of every controller; waits while there is none."""
        waiting = False
        while True:
            ports = list_ports()
            self._report(ports)
            if not ports:
                if not waiting:
                    print("MIDI: waiting for a controller (USB, or Bluetooth from the app's MIDI screen; "
                          "`aconnect -i` lists the ports)")
                    waiting = True
                time.sleep(self.poll)
                continue
            waiting = False
            cmd = [ASEQDUMP, "-p", ",".join(sorted(ports))]
            if shutil.which("stdbuf"):
                cmd = ["stdbuf", "-oL"] + cmd       # line-buffered, so knob moves arrive at once
            try:
                self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, bufsize=1)
            except OSError as e:
                print(f"! MIDI: cannot run aseqdump ({e})")
                time.sleep(self.poll * 5)
                continue
            stop = threading.Event()
            threading.Thread(target=self._watch, args=(ports, self.proc, stop), daemon=True,
                             name="midi-ports").start()
            for line in self.proc.stdout:
                if "Invalid port" in line or "Cannot connect" in line:
                    break                           # a port vanished between listing and starting
                m = SOURCE.match(line)
                if m:
                    yield ports.get(f"{m.group(1)}:{m.group(2)}", ""), line
            stop.set()
            try:
                self.proc.terminate()
            except OSError:
                pass
            self.proc.wait()
            time.sleep(0.2)

    def _watch(self, ports, proc, stop):
        """Restart aseqdump when a controller comes or goes."""
        while not stop.wait(self.poll):
            now = list_ports()
            if now != ports:                        # lines() lists again and reports the change
                try:
                    proc.terminate()
                except OSError:
                    pass
                return

    def stop(self):
        if self.proc:
            try:
                self.proc.terminate()
            except OSError:
                pass
