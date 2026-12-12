"""Bluetooth LE MIDI controllers (M-Vave Chocolate / Chocolate Pro, Livtra NexFoot…), set up from the app.

The Pi's Bluetooth runs two roles at once: the phone app connects TO the pedal (melon-ble, GATT
server), and the pedal connects to the controllers (here, as the central). BlueZ's MIDI support turns
a connected controller into an ALSA MIDI port named after it, which midi_input.py reads like a USB one.

Everything goes through `bluetoothctl` on one background thread, one job at a time: connecting can
take 10-20 s and must never block the pedal. Between jobs the thread reconnects the saved controllers
that are switched off / out of range (backing off up to once a minute), so a controller switched on
mid-gig comes back by itself.

The pedal's user must be allowed to use BlueZ: melon-pedald.service runs with the `bluetooth` group.
BlueZ must be built with MIDI support (Raspberry Pi OS / Debian's is); if a controller connects but no
MIDI port appears, the result message says so.

  ev "midi" fields from here (each message carries the ones that changed):
    saved  [{"mac","name","connected":bool,"port":"CHOCOLATE"|null}]   controllers the pedal remembers
    found  [{"mac","name","midi":bool,"rssi":-60|null}]                after a scan (MIDI ones first)
    bt     {"available":bool,"why":"..."}                             Bluetooth usable from the pedal
    busy   "Scanning…" | null
    result {"ok":bool,"msg":"..."}                                     after add / forget

File: ~/.config/melon-pedald/bt_midi.json   {"devices": [{"mac","name"}]}
"""
import json
import os
import queue
import re
import subprocess
import threading
import time

BLUETOOTHCTL = "bluetoothctl"
BT_PATH = os.path.expanduser("~/.config/melon-pedald/bt_midi.json")
MIDI_UUID = "03b80e5a-ede8-4b33-a751-6ce34ec4c700"     # BLE-MIDI service
SCAN_SECONDS = 8
TICK = 10.0                    # seconds between reconnect checks when idle
BACKOFF = (10, 20, 40, 60)     # seconds before the next reconnect try of a missing controller
PORT_WAIT = 8.0                # seconds to wait for the ALSA MIDI port after connecting
MAC = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$", re.I)
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x01|\x02")
SEEN = re.compile(r"\[(NEW|CHG)\]\s+Device\s+(([0-9A-F]{2}:){5}[0-9A-F]{2})\s*(.*)", re.I)


class BtError(RuntimeError):
    pass


def btctl(*args, timeout=15, check=True):
    """Run bluetoothctl non-interactively; output without colour codes."""
    try:
        r = subprocess.run([BLUETOOTHCTL, *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise BtError("bluetoothctl is not installed")
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        if not check:
            return ANSI.sub("", out)
        raise BtError("Bluetooth did not answer in time")
    out = ANSI.sub("", (r.stdout or "") + (r.stderr or ""))
    if check and r.returncode != 0:
        lines = [l.strip() for l in out.splitlines() if l.strip()]
        msg = lines[-1] if lines else f"bluetoothctl failed ({r.returncode})"
        raise BtError(_friendly(msg))
    return out


def _friendly(msg):
    if "No default controller" in msg:
        return "The pedal has no Bluetooth adapter (or it is off)"
    if "Not authorized" in msg or "AccessDenied" in msg or "Access denied" in msg:
        return "No permission to use Bluetooth (melon-pedald must run with the bluetooth group)"
    if "not available" in msg:
        return "Controller not found: switch it on and keep it close"
    return msg.removeprefix("Failed to connect: ").removeprefix("org.bluez.Error.")


def parse_info(text):
    """`bluetoothctl info MAC` -> {"exists","name","connected","paired","trusted","midi","rssi"}."""
    d = {"exists": False, "name": "", "connected": False, "paired": False, "trusted": False,
         "midi": False, "rssi": None}
    for line in text.splitlines():
        line = line.strip()
        if (line.startswith("Device ") and "not available" not in line
                and MAC.match(line.split()[1] if len(line.split()) > 1 else "")):
            d["exists"] = True
        key, _, val = line.partition(":")
        val = val.strip()
        if key == "Name" or (key == "Alias" and not d["name"]):
            d["name"] = val
        elif key in ("Connected", "Paired", "Trusted"):
            d[key.lower()] = val.startswith("yes")
        elif key == "UUID" and MIDI_UUID in line.lower():
            d["midi"] = True
        elif key == "RSSI":                    # "-60" or "0xffffffc4 (-60)"
            m = re.search(r"\((-?\d+)\)", val) or re.match(r"(-?\d+)", val)
            if m:
                d["rssi"] = int(m.group(1))
    return d


def parse_seen(text):
    """MAC -> name for every device a scan reported ([NEW] / [CHG] lines)."""
    seen = {}
    for line in text.splitlines():
        m = SEEN.search(line)
        if m:
            mac = m.group(2).upper()
            rest = m.group(4).strip()
            if rest and ":" not in rest.split()[0] and not rest.startswith(("RSSI", "TxPower", "ManufacturerData",
                                                                             "ServiceData", "UUIDs", "Connected")):
                seen[mac] = rest
            else:
                seen.setdefault(mac, "")
    return seen


def port_for(name, ports):
    """The ALSA MIDI port (name) that belongs to controller `name`, or None."""
    n = (name or "").strip().lower()
    if not n:
        return None
    for pname in ports.values():
        if n in pname.lower() or pname.lower() in n:
            return pname
    return None


class BtMidi:
    def __init__(self, notify, ports_fn, path=BT_PATH, reconnect=True):
        self.notify = notify              # callback(dict) -> {"ev":"midi", ...} to the apps
        self.ports_fn = ports_fn          # () -> {addr: name} MIDI inputs being read now
        self.path = path
        self.devices = []                 # [{"mac","name"}] saved controllers
        self.saved = []                   # last status of the saved ones (for ev "midi")
        self.bt = {"available": True, "why": ""}
        self.reconnect = reconnect
        self._retry = {}                  # mac -> (tries, monotonic time of the next try)
        self.jobs = queue.Queue()
        self.load()
        self.saved = [{"mac": d["mac"], "name": d["name"], "connected": False, "port": None} for d in self.devices]
        threading.Thread(target=self._run, daemon=True, name="bt-midi").start()

    # ---------------------------------------------------------------- file
    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            print(f"! could not read the Bluetooth MIDI list ({e})")
            return
        devs = data.get("devices") if isinstance(data, dict) else None
        if isinstance(devs, list):
            self.devices = [{"mac": str(d["mac"]).upper(), "name": str(d.get("name", ""))}
                            for d in devs if isinstance(d, dict) and MAC.match(str(d.get("mac", "")))]

    def save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"devices": self.devices}, f, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"! could not save the Bluetooth MIDI list ({e})")

    # ------------------------------------------- called from the remote API
    def request(self, op, msg):
        self.jobs.put((op, dict(msg)))

    def ports_changed(self):
        """A MIDI port came or went: refresh the saved controllers' status soon."""
        self.jobs.put(("midi_refresh", {}))

    # --------------------------------------------------------------- worker
    def _run(self):
        while True:
            try:
                op, msg = self.jobs.get(timeout=TICK)
            except queue.Empty:
                op, msg = "tick", {}
            try:
                if op == "midi_status":
                    self._send_status(force=True)
                elif op == "midi_refresh":
                    self._send_status()
                elif op == "midi_scan":
                    self._scan()
                elif op == "midi_add":
                    self._add(str(msg.get("mac", "")).upper(), str(msg.get("name", "") or ""))
                elif op == "midi_forget":
                    self._forget(str(msg.get("mac", "")).upper())
                elif op == "tick" and self.reconnect and self.devices:
                    self._reconnect()
            except BtError as e:
                if op == "tick":
                    continue
                self.notify({"busy": None, "result": {"ok": False, "msg": str(e)}})
            except Exception as e:        # never let the worker die
                print(f"! bt-midi {op}: {e!r}")
                if op != "tick":
                    self.notify({"busy": None, "result": {"ok": False, "msg": f"{op}: {e}"}})

    def _info(self, mac):
        return parse_info(btctl("info", mac, check=False, timeout=8))

    def _status(self):
        ports = self.ports_fn()
        out = []
        for d in self.devices:
            info = self._info(d["mac"])
            out.append({"mac": d["mac"], "name": d["name"] or info["name"],
                        "connected": info["connected"], "port": port_for(d["name"] or info["name"], ports)})
        return out

    def _check_adapter(self):
        try:
            out = btctl("show", timeout=6, check=False)
        except BtError as e:
            self.bt = {"available": False, "why": str(e)}
            return
        if "No default controller" in out or "Controller" not in out:
            self.bt = {"available": False, "why": "The pedal has no Bluetooth adapter (or it is off)"}
        elif "Powered: no" in out:
            self.bt = {"available": False, "why": "The pedal's Bluetooth is switched off"}
        else:
            self.bt = {"available": True, "why": ""}

    def _send_status(self, force=False, **extra):
        before = (json.dumps(self.saved), json.dumps(self.bt))
        if force:
            self._check_adapter()
        self.saved = self._status() if self.devices else []
        changed = (json.dumps(self.saved), json.dumps(self.bt)) != before
        if force or changed or extra:
            self.notify({"saved": self.saved, "bt": self.bt, **extra})

    def _scan(self):
        self._check_adapter()
        if not self.bt["available"]:
            raise BtError(self.bt["why"])
        self.notify({"busy": "Scanning for Bluetooth MIDI controllers…", "result": None})
        out = btctl("--timeout", str(SCAN_SECONDS), "scan", "on", timeout=SCAN_SECONDS + 10, check=False)
        seen = parse_seen(out)
        saved = {d["mac"] for d in self.devices}
        found = []
        for mac, name in seen.items():
            if mac in saved:
                continue
            info = self._info(mac)
            name = info["name"] or name
            if not name or name.replace("-", ":").upper() == mac:   # nameless beacons: not a controller
                continue
            found.append({"mac": mac, "name": name, "midi": info["midi"], "rssi": info["rssi"]})
        found.sort(key=lambda f: (not f["midi"], -(f["rssi"] if f["rssi"] is not None else -999), f["name"].lower()))
        print(f"bt-midi: scan found {sum(f['midi'] for f in found)} MIDI controller(s), {len(found)} device(s)")
        self._send_status(force=True, busy=None, found=found)

    def _connect(self, mac):
        """Connect (scanning first if BlueZ doesn't know the device right now). Raises BtError."""
        info = self._info(mac)
        if not info["exists"]:
            btctl("--timeout", "6", "scan", "on", timeout=16, check=False)
        out = btctl("--timeout", "25", "connect", mac, timeout=35, check=False)
        if "Connection successful" not in out and not self._info(mac)["connected"]:
            lines = [l.strip() for l in out.splitlines() if "Failed" in l or "Error" in l or "not available" in l]
            raise BtError(_friendly(lines[-1]) if lines else "Could not connect")

    def _wait_port(self, name):
        t = time.monotonic() + PORT_WAIT
        while time.monotonic() < t:
            p = port_for(name, self.ports_fn())
            if p:
                return p
            time.sleep(0.5)
        return None

    def _add(self, mac, name):
        if not MAC.match(mac):
            raise BtError("Not a Bluetooth address")
        self._check_adapter()
        if not self.bt["available"]:
            raise BtError(self.bt["why"])
        label = name or mac
        self.notify({"busy": f"Connecting to {label}…", "result": None})
        print(f"bt-midi: adding {label} {mac} (app)")
        btctl("trust", mac, check=False, timeout=8)
        try:
            self._connect(mac)
        except BtError:
            # some controllers want to be paired (bonded) first
            btctl("--agent", "NoInputNoOutput", "pair", mac, check=False, timeout=30)
            self._connect(mac)
        info = self._info(mac)
        name = info["name"] or name or mac
        if not any(d["mac"] == mac for d in self.devices):
            self.devices.append({"mac": mac, "name": name})
        else:
            for d in self.devices:
                if d["mac"] == mac:
                    d["name"] = name
        self.save()
        self._retry.pop(mac, None)
        port = self._wait_port(name)
        if port:
            msg = {"ok": True, "msg": f"{name} connected: its buttons now reach the pedal"}
        else:
            msg = {"ok": False, "msg": f"{name} is connected, but no MIDI port appeared. Is it in "
                                       f"Bluetooth MIDI mode? (BlueZ on the pedal needs MIDI support)"}
        print(f"bt-midi: {msg['msg']}")
        self._send_status(force=True, busy=None, result=msg, found=[])

    def _forget(self, mac):
        d = next((d for d in self.devices if d["mac"] == mac), None)
        if d is None:
            raise BtError("This controller is not saved")
        self.devices.remove(d)
        self.save()
        self._retry.pop(mac, None)
        btctl("disconnect", mac, check=False, timeout=10)
        btctl("remove", mac, check=False, timeout=10)
        print(f"bt-midi: forgot {d['name'] or mac} (app)")
        self._send_status(force=True, busy=None, result={"ok": True, "msg": f"Forgot {d['name'] or mac}"})

    def _reconnect(self):
        """Bring back saved controllers that are switched on again (backs off while they are off)."""
        now = time.monotonic()
        for d in list(self.devices):
            mac = d["mac"]
            if self._info(mac)["connected"]:
                self._retry.pop(mac, None)
                continue
            tries, when = self._retry.get(mac, (0, 0.0))
            if now < when:
                continue
            try:
                self._connect(mac)
                print(f"bt-midi: {d['name'] or mac} reconnected")
                self._retry.pop(mac, None)
            except BtError:
                self._retry[mac] = (tries + 1, time.monotonic() + BACKOFF[min(tries, len(BACKOFF) - 1)])
        self._send_status()
