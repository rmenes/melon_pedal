"""MIDI controllers: MIDI map, all MIDI inputs at once, Bluetooth MIDI setup (fake aconnect / aseqdump /
bluetoothctl). No Pi, ALSA or Bluetooth needed.

Run from software/melon-pedald:   python3 -m unittest tests/test_midi.py -v
"""
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melon_pedald import bt_midi, midi_input, midi_map                   # noqa: E402
from melon_pedald.__main__ import Pedal                                  # noqa: E402
from melon_pedald.display import Display                                 # noqa: E402
from melon_pedald.presets import PresetStore                             # noqa: E402
from tests.test_chain import COSTS, IDX, PLUGINS, Recorder, costs        # noqa: E402


def cc(ch, num, value, src="20:0"):
    return f"{src:>6}   Control change          {ch - 1}, controller {num}, value {value}"


def pc(ch, program, src="20:0"):
    return f"{src:>6}   Program change          {ch - 1}, program {program}"


def script(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + textwrap.dedent(body))
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


class MapTest(unittest.TestCase):
    def test_empty_by_default_program_changes_follow_the_setting(self):
        m = midi_map.MidiMap(path=None)
        self.assertIsNone(m.match("pc", 1, 5, 0, "CHOCOLATE"))

    def test_cc_press_fires_once_per_press(self):
        m = midi_map.MidiMap(path=None)
        m.set_rules([{"type": "cc", "num": 20, "when": "press", "action": "preset_next"}])
        self.assertIsNotNone(m.match("cc", 1, 20, 127))
        self.assertIsNone(m.match("cc", 1, 20, 100))      # still held / expression in the upper half
        self.assertIsNone(m.match("cc", 1, 20, 0))        # released
        self.assertIsNotNone(m.match("cc", 1, 20, 127))   # next press

    def test_release_and_any(self):
        m = midi_map.MidiMap(path=None)
        m.set_rules([{"type": "cc", "num": 21, "when": "release", "action": "bypass"},
                     {"type": "cc", "num": 22, "when": "any", "action": "bypass"}])
        self.assertIsNone(m.match("cc", 1, 21, 127))
        self.assertIsNotNone(m.match("cc", 1, 21, 0))
        self.assertIsNotNone(m.match("cc", 1, 22, 127))
        self.assertIsNotNone(m.match("cc", 1, 22, 0))       # latching switch: every message

    def test_specific_beats_generic_channel_and_source_filter(self):
        m = midi_map.MidiMap(path=None)
        m.set_rules([{"type": "pc", "num": -1, "action": "preset_next"},
                     {"type": "pc", "num": 3, "action": "bypass"},
                     {"type": "pc", "num": 4, "ch": 2, "action": "bypass_on"},
                     {"type": "pc", "num": 5, "src": "chocolate", "action": "bypass_off"}])
        self.assertEqual(m.match("pc", 1, 3)["action"], "bypass")
        self.assertEqual(m.match("pc", 1, 4)["action"], "preset_next")     # rule is for channel 2 only
        self.assertEqual(m.match("pc", 2, 4)["action"], "bypass_on")
        self.assertEqual(m.match("pc", 1, 5, src="Nexfoot MIDI")["action"], "preset_next")
        self.assertEqual(m.match("pc", 1, 5, src="CHOCOLATE")["action"], "bypass_off")

    def test_bad_rules_are_refused_and_nothing_changes(self):
        m = midi_map.MidiMap(path=None)
        before = m.to_list()
        for bad in ({"type": "nrpn", "action": "bypass"}, {"type": "cc", "num": 200, "action": "bypass"},
                    {"type": "cc", "num": -1, "action": "bypass"}, {"type": "pc", "action": "explode"},
                    {"type": "pc", "num": 1, "action": "preset", "slot": 24}, {"type": "cc", "ch": 17, "action": "bypass"},
                    {"type": "cc", "num": 1, "action": "scene", "slot": 4}):
            with self.assertRaises(ValueError):
                m.set_rules([{"type": "pc", "action": "bypass"}, bad])
        self.assertEqual(m.to_list(), before)

    def test_saved_and_loaded(self):
        path = os.path.join(tempfile.mkdtemp(), "midi.json")
        m = midi_map.MidiMap(path)
        m.set_rules([{"type": "cc", "num": 20, "action": "preset", "slot": 7, "src": " CHOCOLATE "}])
        again = midi_map.MidiMap(path)
        self.assertEqual(again.rules, [{"type": "cc", "ch": 0, "num": 20, "when": "press", "action": "preset",
                                        "slot": 7, "src": "CHOCOLATE"}])
        again.reset()
        self.assertEqual(midi_map.MidiMap(path).rules, [])


class PedalMidiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = PresetStore(os.path.join(self.tmp, "presets.json"))
        self.pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1", "system:playback_2"],
                           Display(enabled=False), self.store, costs(COSTS))
        p = self.pedal
        p.load(IDX["Dirt"])
        p.save_preset(0, "Crunch")
        p.load(IDX["Chorus"])
        p.save_preset(2, "Wobble")                # slot 1 stays empty
        p.load(IDX["Delay 2290"])
        p.save_preset(5, "Echo")
        p.load_preset(0)

    def test_program_change_loads_preset(self):
        self.pedal.midi(pc(1, 2), "CHOCOLATE")         # no rule: the Program Change setting (chain presets)
        self.assertEqual(self.pedal.slot, 2)
        self.assertEqual(self.pedal.chain[0].plugin.name, "Melon Chorus")

    def test_a_rule_beats_the_program_change_setting(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "pc", "num": 2, "action": "bypass"}])
        p.midi(pc(1, 2), "CHOCOLATE")
        self.assertTrue(p.bypassed)
        self.assertEqual(p.slot, 0)
        p.midi(pc(1, 5), "CHOCOLATE")                  # no rule for 5: the setting loads 1-06
        self.assertEqual(p.slot, 5)

    def test_scene_action(self):
        p = self.pedal
        p.save_scene(1)
        p.midi_map.set_rules([{"type": "cc", "num": 40, "action": "scene", "slot": 1}])
        p.midi(cc(1, 40, 127), "CHOCOLATE")
        self.assertEqual(p.scene, 1)

    def test_empty_slot_and_high_program_change_nothing(self):
        self.pedal.midi(pc(1, 1), "CHOCOLATE")         # slot 2 (1-02) is empty: no blank chain from MIDI
        self.pedal.midi(pc(1, 99), "CHOCOLATE")
        self.assertEqual(self.pedal.slot, 0)
        self.assertEqual(self.pedal.chain[0].plugin.name, "Melon Dirt")

    def test_next_previous_skip_empty_slots_and_wrap(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "cc", "num": 20, "action": "preset_next"},
                              {"type": "cc", "num": 21, "action": "preset_prev"}])
        seen = []
        for _ in range(4):
            p.midi(cc(1, 20, 127), "CHOCOLATE")
            p.midi(cc(1, 20, 0), "CHOCOLATE")
            seen.append(p.slot)
        self.assertEqual(seen, [2, 5, 0, 2])
        p.midi(cc(1, 21, 127), "CHOCOLATE")
        self.assertEqual(p.slot, 0)

    def test_bypass_toggle_on_off(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "cc", "num": 30, "when": "any", "action": "bypass"},
                              {"type": "pc", "num": 10, "action": "bypass_on"},
                              {"type": "pc", "num": 11, "action": "bypass_off"}])
        p.midi(cc(1, 30, 127), "CHOCOLATE")
        self.assertTrue(p.bypassed)
        p.midi(cc(1, 30, 0), "CHOCOLATE")
        self.assertFalse(p.bypassed)
        p.midi(pc(1, 10), "X")
        p.midi(pc(1, 10), "X")
        self.assertTrue(p.bypassed)
        p.midi(pc(1, 11), "X")
        self.assertFalse(p.bypassed)

    def test_nexfoot_knob_ccs_stay_knobs_other_controllers_use_the_map(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "cc", "num": 21, "action": "bypass"}])   # 21 = NexFoot knob A press
        p.midi(cc(1, 21, 0), "Nexfoot MIDI")       # NexFoot press A (sends 0) = bypass via the knob logic
        p.midi(cc(1, 21, 127), "Nexfoot MIDI")     # release
        self.assertTrue(p.bypassed)
        p.midi(cc(1, 21, 127), "CHOCOLATE")        # the same CC from another controller: the map
        self.assertFalse(p.bypassed)

    def test_listener_sees_every_message(self):
        got = []
        self.pedal.midi_listener = got.append
        self.pedal.midi(cc(3, 64, 99), "CHOCOLATE")
        self.pedal.midi(pc(16, 4), "CHOCOLATE")
        self.assertEqual(got, [{"src": "CHOCOLATE", "type": "cc", "ch": 3, "num": 64, "value": 99},
                               {"src": "CHOCOLATE", "type": "pc", "ch": 16, "num": 4, "value": 0}])


class RemoteMidiTest(unittest.TestCase):
    def test_midi_ops_over_tcp(self):
        import socket
        from melon_pedald.remote import RemoteHub
        hub = RemoteHub(port=0)
        display = hub.wrap(Display(enabled=False))
        pedal = Pedal(Recorder(), PLUGINS, ["system:capture_1"], ["system:playback_1"], display,
                      PresetStore(os.path.join(tempfile.mkdtemp(), "p.json")), costs(COSTS))
        pedal.midi_ports = {"20:0": "Nexfoot MIDI"}
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        hub.addr = ("127.0.0.1", port)
        hub.start(pedal)
        pedal.load(IDX["Dirt"])
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        f = s.makefile("r")

        def send(m):
            s.sendall((json.dumps(m) + "\n").encode())

        def until(pred, what):
            t = time.time() + 5
            while time.time() < t:
                m = json.loads(f.readline())
                if pred(m):
                    return m
            self.fail(f"no {what}")

        send({"op": "hello"})
        until(lambda m: m.get("ev") == "hello" and "midi" in m["features"], "hello with midi")
        m = until(lambda m: m.get("ev") == "midi", "midi")
        self.assertEqual(m["ports"], [{"addr": "20:0", "name": "Nexfoot MIDI", "bt": False}])
        self.assertEqual(m["rules"], midi_map.default_rules())
        self.assertIn(["preset_next", "Next preset"], m["actions"])
        self.assertEqual(m["slots"], 24)

        send({"op": "midi_map_set", "rules": [{"type": "cc", "num": 20, "action": "bypass"}]})
        m = until(lambda m: m.get("ev") == "midi", "midi after set")
        self.assertEqual(m["rules"][0]["action"], "bypass")
        send({"op": "midi_map_set", "rules": [{"type": "cc", "num": 999, "action": "bypass"}]})
        until(lambda m: m.get("ev") == "error" and "midi_map_set" in m["msg"], "refused rule")
        self.assertEqual(pedal.midi_map.rules[0]["num"], 20)

        send({"op": "midi_watch", "on": True})
        send({"op": "get", "what": "midi"})                 # ordered after the watch on the same socket
        until(lambda m: m.get("ev") == "midi", "midi again")
        pedal.midi(cc(1, 20, 127), "CHOCOLATE")
        ev = until(lambda m: m.get("ev") == "midi_in", "midi_in")
        self.assertEqual((ev["src"], ev["type"], ev["num"], ev["value"]), ("CHOCOLATE", "cc", 20, 127))
        until(lambda m: m.get("ev") == "bypass" and m["on"], "bypass from the map")

        send({"op": "midi_map_reset"})
        m = until(lambda m: m.get("ev") == "midi", "midi after reset")
        self.assertEqual(m["rules"], midi_map.default_rules())
        s.close()


class MidiInputTest(unittest.TestCase):
    def setUp(self):
        self.bin = tempfile.mkdtemp()
        self.old = (midi_input.ACONNECT, midi_input.ASEQDUMP)

    def tearDown(self):
        midi_input.ACONNECT, midi_input.ASEQDUMP = self.old

    def test_ports_and_lines_with_source_names(self):
        midi_input.ACONNECT = script(self.bin, "aconnect", """\
            echo "client 0: 'System' [type=kernel]"
            echo "    0 'Timer           '"
            echo "    1 'Announce        '"
            echo "client 14: 'Midi Through' [type=kernel]"
            echo "    0 'Midi Through Port-0'"
            echo "client 20: 'Nexfoot MIDI' [type=kernel,card=2]"
            echo "    0 'Nexfoot MIDI MIDI 1'"
            echo "client 128: 'CHOCOLATE' [type=user,pid=312]"
            echo "    0 'CHOCOLATE Bluetooth'"
            echo "client 129: 'PipeWire-System' [type=user,pid=900]"
            echo "    0 'input'"
            """)
        self.assertEqual(midi_input.list_ports(), {"20:0": "Nexfoot MIDI", "128:0": "CHOCOLATE"})
        midi_input.ASEQDUMP = script(self.bin, "aseqdump", """\
            echo "Waiting for data. Press Ctrl+C to end."
            echo "Source  Event                  Ch  Data"
            echo " 20:0   Control change          0, controller 57, value 64"
            echo "128:0   Program change          0, program 3"
            sleep 30
            """)
        seen = []
        mi = midi_input.MidiInput(on_ports=lambda ports, new, gone: seen.append((sorted(new), gone)), poll=0.2)
        lines = mi.lines()
        a = next(lines)
        b = next(lines)
        mi.stop()
        self.assertEqual(a[0], "Nexfoot MIDI")
        self.assertIn("controller 57", a[1])
        self.assertEqual(b[0], "CHOCOLATE")
        self.assertIn("program 3", b[1])
        self.assertEqual(seen, [(["CHOCOLATE", "Nexfoot MIDI"], [])])


FAKE_BTCTL = """\
STATE="{state}"
case "$1" in --timeout|--agent) shift; shift;; esac
cmd="$1"; mac="$2"
case "$cmd" in
  show) echo "Controller B8:27:EB:00:00:01 (public)"; echo "	Powered: yes";;
  scan) echo "Discovery started"
        echo "[NEW] Device F0:F0:00:00:00:01 CHOCOLATE"
        echo "[NEW] Device AA:00:00:00:00:02 Some Speaker"
        echo "[CHG] Device AA:00:00:00:00:03 RSSI: -70"
        echo "[NEW] Device AA:00:00:00:00:04 AA-00-00-00-00-04";;
  info) case "$mac" in
          F0:F0:00:00:00:01)
            echo "Device F0:F0:00:00:00:01 (random)"; echo "	Name: CHOCOLATE"
            if [ -f "$STATE/connected" ]; then echo "	Connected: yes"; else echo "	Connected: no"; fi
            echo "	UUID: Vendor specific           (03b80e5a-ede8-4b33-a751-6ce34ec4c700)"
            echo "	RSSI: -52";;
          AA:00:00:00:00:02)
            echo "Device AA:00:00:00:00:02 (public)"; echo "	Name: Some Speaker"; echo "	Connected: no"
            echo "	RSSI: 0xffffffb5 (-75)";;
          *) echo "Device $mac not available"; exit 1;;
        esac;;
  trust) echo "Changing $mac trust succeeded";;
  connect) touch "$STATE/connected"; echo "Attempting to connect to $mac"; echo "Connection successful";;
  disconnect) rm -f "$STATE/connected"; echo "Successful disconnected";;
  remove) echo "Device has been removed";;
esac
"""


class BtMidiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = (bt_midi.BLUETOOTHCTL, bt_midi.PORT_WAIT)
        bt_midi.BLUETOOTHCTL = script(self.tmp, "bluetoothctl", FAKE_BTCTL.format(state=self.tmp))
        bt_midi.PORT_WAIT = 1.0
        self.ports = {}
        self.events = []

    def tearDown(self):
        bt_midi.BLUETOOTHCTL, bt_midi.PORT_WAIT = self.old

    def wait_for(self, key, timeout=8):
        t = time.time() + timeout
        while time.time() < t:
            for e in self.events:
                if key(e):
                    return e
            time.sleep(0.05)
        self.fail(f"no event; got {self.events}")

    def test_parse_info_and_seen(self):
        d = bt_midi.parse_info("Device AA:00:00:00:00:02 (public)\n\tName: X\n\tConnected: yes\n"
                               "\tRSSI: 0xffffffb5 (-75)\n\tUUID: Vendor specific (03b80e5a-ede8-4b33-a751-6ce34ec4c700)")
        self.assertEqual((d["exists"], d["name"], d["connected"], d["midi"], d["rssi"]), (True, "X", True, True, -75))
        self.assertFalse(bt_midi.parse_info("Device AA:00:00:00:00:09 not available")["exists"])
        seen = bt_midi.parse_seen("[NEW] Device F0:F0:00:00:00:01 CHOCOLATE\n[CHG] Device F0:F0:00:00:00:01 RSSI: -50\n")
        self.assertEqual(seen, {"F0:F0:00:00:00:01": "CHOCOLATE"})

    def test_scan_add_reconnect_forget(self):
        path = os.path.join(self.tmp, "bt_midi.json")
        bt = bt_midi.BtMidi(self.events.append, lambda: dict(self.ports), path=path, reconnect=False)
        bt.request("midi_scan", {})
        found = self.wait_for(lambda e: "found" in e)["found"]
        self.assertEqual([f["name"] for f in found], ["CHOCOLATE", "Some Speaker"])   # MIDI first, nameless out
        self.assertTrue(found[0]["midi"])
        self.assertEqual(found[0]["rssi"], -52)

        self.ports = {"128:0": "CHOCOLATE"}           # BlueZ made the ALSA MIDI port
        bt.request("midi_add", {"mac": "f0:f0:00:00:00:01", "name": "CHOCOLATE"})
        res = self.wait_for(lambda e: (e.get("result") or {}).get("msg", "").startswith("CHOCOLATE connected"))
        self.assertEqual(res["saved"], [{"mac": "F0:F0:00:00:00:01", "name": "CHOCOLATE", "connected": True,
                                         "port": "CHOCOLATE"}])
        with open(path) as f:
            self.assertEqual(json.load(f), {"devices": [{"mac": "F0:F0:00:00:00:01", "name": "CHOCOLATE"}]})

        # switched off -> the reconnect pass brings it back
        os.remove(os.path.join(self.tmp, "connected"))
        bt._reconnect()
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "connected")))

        self.events.clear()
        bt.request("midi_forget", {"mac": "F0:F0:00:00:00:01"})
        res = self.wait_for(lambda e: (e.get("result") or {}).get("msg", "").startswith("Forgot"))
        self.assertEqual(res["saved"], [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "connected")))

    def test_connected_but_no_midi_port_says_so(self):
        bt = bt_midi.BtMidi(self.events.append, lambda: {}, path=None, reconnect=False)
        bt.request("midi_add", {"mac": "F0:F0:00:00:00:01", "name": "CHOCOLATE"})
        res = self.wait_for(lambda e: e.get("result"))
        self.assertFalse(res["result"]["ok"])
        self.assertIn("no MIDI port", res["result"]["msg"])

    def test_unknown_device_fails_cleanly(self):
        bt = bt_midi.BtMidi(self.events.append, lambda: {}, path=None, reconnect=False)
        bt.request("midi_add", {"mac": "11:22:33:44:55:66"})
        res = self.wait_for(lambda e: e.get("result"))
        self.assertFalse(res["result"]["ok"])


if __name__ == "__main__":
    unittest.main()
