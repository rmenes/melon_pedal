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

from melon_pedald import bt_midi, midi_input, midi_map, midi_output                   # noqa: E402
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
        self.assertEqual(got, [{"src": "CHOCOLATE", "type": "cc", "ch": 3, "num": 64, "value": 99, "own": True},
                               {"src": "CHOCOLATE", "type": "pc", "ch": 16, "num": 4, "value": 0, "own": True}])


    # ---- functions beyond presets / scenes / bypass
    def rules(self, *rules):
        self.pedal.midi_map.set_rules([{"type": "cc", **r} for r in rules])

    def test_parameter_follows_the_controller_in_its_range(self):
        p = self.pedal
        dirt = PLUGINS[IDX["Dirt"]]
        gain = dirt.controls[0]                        # 0..10
        self.rules({"num": 11, "action": "param", "plugin": dirt.uri, "param": gain.key, "lo": 20, "hi": 80})
        p.midi(cc(1, 11, 0), "X")
        self.assertAlmostEqual(p.values[gain.key], 2.0)
        p.midi(cc(1, 11, 127), "X")
        self.assertAlmostEqual(p.values[gain.key], 8.0)
        self.assertIn(f"{gain.key} 8", p.engine.log[-1])
        self.assertTrue(p.edited)
        self.rules({"num": 11, "action": "param", "plugin": dirt.uri, "param": gain.key, "lo": 100, "hi": 0})
        p.midi(cc(1, 11, 127), "X")
        self.assertAlmostEqual(p.values[gain.key], 0.0)         # reversed

    def test_parameter_of_another_block_and_of_a_plugin_not_in_the_chain(self):
        p = self.pedal
        dirt, chorus = PLUGINS[IDX["Dirt"]], PLUGINS[IDX["Chorus"]]
        self.rules({"num": 11, "action": "param", "plugin": dirt.uri, "param": dirt.controls[0].key})
        p.add_block(IDX["Chorus"])                      # the selected block is the chorus now
        self.assertIs(p.plugin, chorus)
        p.midi(cc(1, 11, 127), "X")
        self.assertAlmostEqual(p.chain[0].values[dirt.controls[0].key], 10.0)
        p.load_preset(5)                                # only a delay
        before = list(p.engine.log)
        p.midi(cc(1, 11, 0), "X")
        self.assertEqual(p.engine.log, before)

    def test_parameter_switch(self):
        p = self.pedal
        dirt = PLUGINS[IDX["Dirt"]]
        k = dirt.controls[1].key                        # mix 0..100, at 50
        self.rules({"num": 12, "action": "param_toggle", "plugin": dirt.uri, "param": k, "lo": 10, "hi": 90})
        got = []
        for _ in range(3):
            p.midi(cc(1, 12, 127), "X")
            p.midi(cc(1, 12, 0), "X")
            got.append(round(p.values[k]))
        self.assertEqual(got, [90, 10, 90])

    def test_blocks_by_plugin_and_by_position(self):
        p = self.pedal
        p.add_block(IDX["Chorus"])
        self.rules({"num": 1, "action": "block", "plugin": PLUGINS[IDX["Chorus"]].uri},
                   {"num": 2, "action": "block_off", "slot": 0},
                   {"num": 3, "action": "block_on", "slot": 0},
                   {"num": 4, "action": "block", "slot": 7},
                   {"num": 5, "action": "block_next"})
        for n, want in ((1, [True, False]), (2, [False, False]), (3, [True, False]), (4, [True, False])):
            p.midi(cc(1, n, 127), "X")
            self.assertEqual([b.on for b in p.chain], want)
        cur = p.cur
        p.midi(cc(1, 5, 127), "X")
        self.assertEqual(p.cur, 1 - cur)

    def test_scene_steps_tuner_knob_and_record(self):
        p = self.pedal
        p.save_scene(0)
        p.save_scene(2)
        self.rules({"num": 1, "action": "scene_next"}, {"num": 2, "action": "tuner"},
                   {"num": 3, "action": "knob", "slot": 0}, {"num": 4, "action": "rec"}, {"num": 6, "action": "page_next"})
        p.midi(cc(1, 1, 127), "X")
        self.assertEqual(p.scene, 0)
        p.midi(cc(1, 2, 127), "X")                      # no tuner plugin here: a notice, nothing breaks
        p.midi(cc(1, 4, 127), "X")                      # no recorder either
        gain = p.page_controls()[0]
        p.midi(cc(1, 3, 0), "X")
        p.midi(cc(1, 3, 127), "X")                      # passed the value: picked up
        self.assertAlmostEqual(p.values[gain.key], gain.maximum)
        p.midi(cc(1, 6, 127), "X")

    def test_new_rules_are_checked(self):
        uri = PLUGINS[0].uri
        for bad in ({"type": "pc", "num": 1, "action": "param", "plugin": uri, "param": "x"},
                    {"type": "pc", "num": 1, "action": "knob"}, {"type": "cc", "action": "param", "plugin": uri},
                    {"type": "cc", "action": "param", "param": "x"}, {"type": "cc", "action": "knob", "slot": 4},
                    {"type": "cc", "action": "param", "plugin": uri, "param": "x", "hi": 101},
                    {"type": "cc", "action": "param_toggle", "plugin": uri, "param": "x", "lo": 5, "hi": 5},
                    {"type": "cc", "action": "block", "slot": 10}):
            with self.assertRaises(ValueError):
                midi_map.clean_rule(bad)

    def test_put_delete_revision_and_shadowed(self):
        m = self.pedal.midi_map
        self.assertEqual(m.put(None, {"type": "cc", "num": 1, "action": "bypass"}), 0)
        rev = m.rev
        self.assertEqual(m.put(None, {"type": "cc", "num": 1, "ch": 3, "action": "tuner"}, rev), 1)
        self.assertEqual([m.shadowed(0), m.shadowed(1)], [False, True])
        with self.assertRaises(ValueError):
            m.delete(0, rev)                            # an editor with the old list
        with self.assertRaises(ValueError):
            m.delete(None)
        m.delete(0, m.rev)
        self.assertEqual([r["action"] for r in m.rules], ["tuner"])
        self.assertFalse(m.shadowed(0))


    def test_only_the_pedals_own_channel_acts(self):
        p = self.pedal
        seen = []
        p.midi_listener = seen.append
        p.midi_map.set_rules([{"type": "cc", "ch": 2, "num": 20, "action": "bypass"},
                              {"type": "cc", "num": 21, "action": "bypass"}])
        p.hw.set_midi(1)
        slot = p.slot
        p.midi(pc(2, 5), "CHOCOLATE")
        p.midi(cc(2, 20, 127), "CHOCOLATE")
        p.midi(cc(3, 21, 127), "CHOCOLATE")
        self.assertEqual((p.slot, p.bypassed), (slot, False))
        self.assertEqual([e["own"] for e in seen], [False] * 3)
        self.assertEqual([p.midi_unused(0), p.midi_unused(1)], [True, False])
        p.midi(cc(2, 25, 127), "Nexfoot MIDI")            # knob A pressed, on another channel
        self.assertFalse(p.down[0])
        p.midi(cc(1, 21, 127), "CHOCOLATE")
        self.assertTrue(p.bypassed)
        p.midi(pc(1, 5), "CHOCOLATE")
        self.assertEqual(p.slot, 5)


class MidiOutTest(unittest.TestCase):
    """What goes on to the next pedals. The output is a pseudo terminal / a FIFO instead of a MIDI port."""

    def setUp(self):
        self.old = (midi_output.PROC, midi_output.DEV, midi_output.SYS_TTY, midi_output.RETRY)
        d = tempfile.mkdtemp()
        midi_output.PROC, midi_output.DEV, midi_output.SYS_TTY = (os.path.join(d, x) for x in ("proc", "dev", "tty"))
        midi_output.RETRY = 0.0
        os.makedirs(os.path.join(d, "proc", "card2"))
        os.makedirs(os.path.join(d, "proc", "card3"))
        os.makedirs(midi_output.DEV)
        with open(os.path.join(d, "proc", "card2", "midi0"), "w") as f:
            f.write("UM-ONE\n\nOutput 0\n  Tx bytes     : 0\nInput 0\n  Rx bytes     : 0\n")
        with open(os.path.join(d, "proc", "card3", "midi0"), "w") as f:
            f.write("Input only\n\nInput 0\n  Rx bytes     : 0\n")
        self.fifo = os.path.join(midi_output.DEV, "midiC2D0")
        os.mkfifo(self.fifo)
        self.rd = os.open(self.fifo, os.O_RDONLY | os.O_NONBLOCK)

    def tearDown(self):
        midi_output.PROC, midi_output.DEV, midi_output.SYS_TTY, midi_output.RETRY = self.old
        if self.rd is not None:
            os.close(self.rd)

    def test_every_message_keeps_its_bytes(self):
        e = midi_output.encode
        for line, want in ((cc(3, 7, 100), (3, "b20764")), (pc(16, 127), (16, "cf7f")),
                           (" 20:0   Note on                 1, note 60, velocity 90", (2, "913c5a")),
                           (" 20:0   Note off                1, note 60, velocity 64", (2, "813c40")),
                           (" 20:0   Note off                1, note 60", (2, "813c00")),
                           ("128:0   Polyphonic aftertouch   0, note 60, value 5", (1, "a03c05")),
                           ("128:0   Channel aftertouch      0, value 5", (1, "d005")),
                           ("128:0   Pitch bend              0, value -8192", (1, "e00000")),
                           ("128:0   Pitch bend              0, value 0", (1, "e00040")),
                           ("128:0   Pitch bend              0, value 8191", (1, "e07f7f")),
                           (" 20:0   Clock", (None, "f8")), (" 20:0   Start", (None, "fa")),
                           (" 20:0   Continue", (None, "fb")), (" 20:0   Stop", (None, "fc")),
                           (" 20:0   Song position pointer      value 300", (None, "f22c02")),
                           (" 20:0   Song select                value 3", (None, "f303"))):
            self.assertEqual(e(line), (want[0], bytes.fromhex(want[1])), line)
        for line in ("Waiting for data. Press Ctrl+C to end.", "Source  Event                  Ch  Data", "",
                     " 20:0   Active Sensing", " 20:0   System exclusive           F0 7E 7F 09 01 F7",
                     "  0:1   Port subscribed            20:0 -> 128:0", "  0:0   Queue start                queue 0",
                     " 20:0   Control change          0, controller 7, value 300"):
            self.assertIsNone(e(line), line)

    def test_other_channels_go_out_own_channel_stays(self):
        ch = [1]
        out = midi_output.MidiOut(lambda: ch[0])
        self.assertEqual(out.options(), [("", "Off"), ("usb:UM-ONE", "UM-ONE")])
        self.assertFalse(out.forward(pc(2, 9)))                   # off
        out.select("usb:UM-ONE")
        self.assertTrue(out.status()["out_ok"])
        for line in (pc(1, 4), pc(2, 9), cc(3, 80, 127), " 20:0   Clock"):
            out.forward(line)
        self.assertEqual(os.read(self.rd, 100).hex(), "c109" "b2507f" "f8")
        ch[0] = 0                                                  # any: everything
        out.forward(pc(1, 4))
        self.assertEqual(os.read(self.rd, 100).hex(), "c004")
        out.close()

    def test_unplugged_and_plugged_in_again(self):
        out = midi_output.MidiOut()
        out.select("usb:UM-ONE")
        os.close(self.rd)
        self.rd = None
        self.assertFalse(out.forward(pc(2, 9)))                   # the write fails
        st = out.status()
        self.assertFalse(st["out_ok"])
        self.assertTrue(st["out_why"])
        self.rd = os.open(self.fifo, os.O_RDONLY | os.O_NONBLOCK)
        self.assertTrue(out.forward(pc(2, 9)))
        self.assertEqual(os.read(self.rd, 9).hex(), "c109")
        out.close()

    def test_a_busy_pedal_does_not_hold_up_the_others(self):
        out = midi_output.MidiOut(lambda: 1)
        out.select("usb:UM-ONE")
        lines = out.tee(iter([("CHOCOLATE", pc(1, 4)), ("CHOCOLATE", pc(2, 9))]))
        self.assertEqual(next(lines), ("CHOCOLATE", pc(1, 4)))    # the pedal is now "loading" this one
        t = time.time() + 2
        got = b""
        while not got and time.time() < t:
            try:
                got = os.read(self.rd, 9)
            except BlockingIOError:
                time.sleep(0.01)
        self.assertEqual(got.hex(), "c109")
        self.assertEqual(list(lines), [("CHOCOLATE", pc(2, 9))])
        out.close()

    def test_jack_speed(self):
        import fcntl
        import pty
        import struct
        master, slave = pty.openpty()
        try:
            midi_output.set_midi_baud(slave)
            t = struct.unpack("4IB19s2I", fcntl.ioctl(slave, 0x802C542A, bytes(44)))
            self.assertEqual(t[6:], (31250, 31250))
            os.write(slave, b"\xc1\x0a\x0d\x11")                # no newline / flow control translation
            self.assertEqual(os.read(master, 9), b"\xc1\x0a\x0d\x11")
        finally:
            os.close(master)
            os.close(slave)

    def test_jack_is_offered_only_with_uart3(self):
        self.assertIsNone(midi_output.jack_device())
        real = os.path.join(midi_output.SYS_TTY, "platform", "fe201600.serial", "tty", "ttyAMA3")
        os.makedirs(real)
        os.symlink(real, os.path.join(midi_output.SYS_TTY, "ttyAMA3"))
        self.assertEqual(midi_output.jack_device(), "/dev/ttyAMA3")
        self.assertIn(("jack", "MIDI OUT jack"), midi_output.MidiOut().options())


class LcdEditorTest(unittest.TestCase):
    """The MIDI tab of the pedal's browser."""

    def setUp(self):
        PedalMidiTest.setUp(self)
        self.sent = []
        self.pedal.display._send = self.sent.append

    def open(self, row=0):
        p = self.pedal
        p.open_browser()
        while p.tab != "midi":
            p.menu_press(1)
        p.sel = row
        p.menu_press(3)
        self.assertEqual(p.mode, "midi")

    def line(self, key):
        """Turn knob 1 to line `key`."""
        e = self.pedal.midi_edit
        want = [k for k, _ in e.lines()].index(key)
        while e.row != want:
            self.pedal.step(0, 1 if want > e.row else -1)

    def choose(self, key, text):
        self.line(key)
        e = self.pedal.midi_edit
        self.pedal.step(3, -200, 1)
        for _ in range(200):
            if e.value_text(key) == text:
                return
            self.pedal.step(3, 1)
        self.fail(f"no {text!r} on line {key}")

    def test_learn_choose_save(self):
        p = self.pedal
        self.open()
        p.midi(cc(2, 33, 127), "CHOCOLATE")
        p.midi(cc(2, 33, 0), "CHOCOLATE")
        self.choose("action", "Load preset")
        self.choose("slot", "1-06 Echo")
        self.assertEqual(p.slot, 0)                     # nothing happened on the pedal while editing
        p.menu_press(3)
        self.assertEqual((p.mode, p.tab, p.sel), ("browse", "midi", 1))
        self.assertEqual(p.midi_map.rules, [{"type": "cc", "ch": 0, "num": 33, "when": "press", "action": "preset",
                                             "slot": 5, "src": ""}])
        rows = self.sent[-1]["list"]["rows"]
        self.assertEqual((rows[1]["name"], rows[1]["meta"]), ("Load preset 1-06 Echo", "CC 33 press"))
        p.midi(cc(2, 33, 127), "CHOCOLATE")
        self.assertEqual(p.slot, 5)

    def test_built_in_assignments_are_shown_but_not_edited(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "pc", "num": 1, "action": "bypass"}])
        p.open_browser()
        while p.tab != "midi":
            p.menu_press(1)
        rows = self.sent[-1]["list"]["rows"]
        self.assertEqual(len(rows), 2 + 1 + 4 + 7 + 1)
        self.assertIn({"n": "•", "name": "Open browser", "meta": "NexFoot CC 27 hold"}, rows)
        self.assertEqual((rows[2]["name"], rows[2]["meta"]), ("Channel & OUT", "ch any · OUT off"))
        self.assertEqual((rows[3]["name"], rows[3]["meta"]), ("Turn knob 1", "NexFoot CC 57"))
        self.assertEqual(rows[-1]["name"], "Load preset (0-23)")
        p.sel = 3
        p.show_menu()
        self.assertEqual(self.sent[-1]["list"]["right"], "built in")
        p.menu_press(3)
        self.assertEqual(p.mode, "browse")
        p.hw.set_pc("scene")
        self.assertEqual(p.midi_builtin()[-1]["text"], "Scene A-D")

    def test_channel_and_output_on_the_lcd(self):
        p = self.pedal
        p.midi_out.options = lambda: [("", "Off"), ("usb:UM-ONE", "UM-ONE")]
        self.open(1)
        self.assertEqual(self.sent[-1]["list"]["title"], "Channel & MIDI OUT")
        self.choose("ch", "2")
        self.choose("out", "UM-ONE")
        p.midi(cc(5, 1, 127), "CHOCOLATE")               # does nothing here
        p.menu_press(0)
        self.assertEqual((p.hw.midi_ch, p.hw.midi_out), (0, ""))
        self.assertEqual((p.mode, p.sel), ("browse", 1))
        p.menu_press(3)
        self.choose("ch", "2")
        self.choose("out", "UM-ONE")
        p.menu_press(3)
        self.assertEqual((p.hw.midi_ch, p.hw.midi_out), (2, "usb:UM-ONE"))
        self.assertEqual(self.sent[-1]["list"]["rows"][1]["meta"], "ch 2 · UM-ONE")

    def test_expression_pedal_on_a_parameter(self):
        p = self.pedal
        self.open()
        p.midi(cc(1, 11, 20), "EXP")
        self.choose("action", "Control a parameter")
        self.assertEqual(p.midi_edit.value_text("plugin"), "Dirt")
        self.choose("param", "Mix")
        self.choose("hi", "50%")
        self.assertNotIn("when", [k for k, _ in p.midi_edit.lines()])
        p.menu_press(3)
        self.assertEqual(p.midi_text(p.midi_map.rules[0]), "Dirt: Mix 0-50%")
        p.midi(cc(1, 11, 127), "EXP")
        self.assertAlmostEqual(p.values[PLUGINS[IDX["Dirt"]].controls[1].key], 50.0)

    def test_every_function_can_be_chosen_and_saved(self):
        for action, text in midi_map.ACTIONS.items():
            self.open()
            self.choose("action", text)
            self.pedal.menu_press(3)
            self.assertEqual(self.pedal.midi_map.rules[-1]["action"], action)

    def test_delete_needs_two_presses_and_cancel_keeps(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "pc", "num": 1, "action": "bypass"}])
        self.open(1)
        p.menu_press(2)
        self.assertEqual(len(p.midi_map.rules), 1)
        p.step(0, 1)                                    # moved on: the first press is forgotten
        p.menu_press(2)
        self.choose("num", "7")
        p.menu_press(0)                                 # cancel
        self.assertEqual(p.midi_map.rules[0]["num"], 1)
        self.open(1)
        p.menu_press(2)
        p.menu_press(2)
        self.assertEqual(p.midi_map.rules, [])
        self.assertEqual(p.mode, "browse")

    def test_program_change_can_not_follow_a_value(self):
        p = self.pedal
        self.open()
        self.choose("action", "Turn a pedal knob")
        p.midi(pc(1, 9), "X")
        self.assertEqual(p.midi_edit.rule["action"], "preset_next")
        self.choose("type", "Control Change")
        self.assertEqual(p.midi_edit.rule["when"], "press")

    def test_changed_in_the_app_meanwhile(self):
        p = self.pedal
        p.midi_map.set_rules([{"type": "pc", "num": 1, "action": "bypass"}])
        self.open(1)
        p.midi_map.reset()
        p.menu_press(3)
        self.assertEqual((p.midi_map.rules, p.mode), ([], "browse"))

    def test_a_preset_from_the_app_closes_the_editor(self):
        p = self.pedal
        self.open()
        p.load_preset(2)
        self.assertEqual((p.mode, p.midi_edit), ("play", None))
        p.midi(pc(1, 5), "X")                           # MIDI acts again
        self.assertEqual(p.slot, 5)

    def test_absolute_knobs(self):
        p = self.pedal
        self.open()
        p.turn(0, 127)
        self.assertEqual(p.midi_edit.row, len(p.midi_edit.lines()) - 1)
        p.turn(0, 30)
        p.turn(3, 127)
        self.assertEqual(p.midi_edit.rule["num"], 127)

    def test_gamepad(self):
        from melon_pedald import gamepad
        p = self.pedal
        pad = gamepad.Gamepad(p)
        self.open()
        pad.direction(0, 1)
        pad.direction(1, 0)
        self.assertEqual(p.midi_edit.rule["num"], 1)
        pad.button("a")
        self.assertEqual(p.midi_map.rules[0]["num"], 1)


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
        self.assertEqual(m["builtin"][0], {"type": "cc", "num": 57, "trigger": "CC 57", "text": "Turn knob 1",
                                           "src": "NexFoot"})
        send({"op": "hw_set", "pc": "off"})
        m = until(lambda m: m.get("ev") == "midi", "midi after the Program Change setting")
        self.assertEqual(m["builtin"][-1]["text"], "Nothing (off)")

        send({"op": "hw_set", "midi_ch": 3})
        m = until(lambda m: m.get("ev") == "midi", "midi after the channel")
        self.assertEqual((m["ch"], m["out"], m["outs"][0]), (3, "", ["", "Off"]))
        send({"op": "hw_set", "midi_ch": 17})
        until(lambda m: m.get("ev") == "error", "refused channel")
        send({"op": "hw_set", "midi_ch": 0})
        until(lambda m: m.get("ev") == "midi" and m["ch"] == 0, "any channel again")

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

        uri = PLUGINS[IDX["Dirt"]].uri                      # one rule at a time, with the map's revision
        send({"op": "midi_params", "plugin": uri})
        m = until(lambda m: m.get("ev") == "midi_params", "midi_params")
        self.assertEqual([x["l"] for x in m["params"]], ["Gain", "Mix"])
        rev = pedal.midi_map.rev
        send({"op": "midi_rule_set", "rev": rev, "rule": {"type": "cc", "num": 11, "action": "param", "plugin": uri,
                                                          "param": m["params"][1]["key"]}})
        m = until(lambda m: m.get("ev") == "midi" and len(m["rules"]) == 2, "midi after rule_set")
        self.assertEqual((m["rules"][1]["text"], m["rules"][1]["unused"]), ("Dirt: Mix 0-100%", False))
        self.assertTrue(m["action_info"]["param"]["cc_only"])
        send({"op": "midi_rule_delete", "i": 0, "rev": rev})
        until(lambda m: m.get("ev") == "error" and "changed somewhere else" in m["msg"], "old revision")
        send({"op": "midi_map_set", "rules": m["rules"]})   # what the pedal sent can be sent back
        m = until(lambda m: m.get("ev") == "midi", "midi after sending it back")
        self.assertNotIn("text", pedal.midi_map.rules[1])
        send({"op": "midi_rule_delete", "i": 1, "rev": m["rev"]})
        until(lambda m: m.get("ev") == "midi" and len(m["rules"]) == 1, "midi after delete")

        send({"op": "midi_watch", "on": True, "learn": True})
        send({"op": "get", "what": "midi"})
        until(lambda m: m.get("ev") == "midi", "midi")
        was = pedal.bypassed
        pedal.midi(cc(1, 20, 0), "CHOCOLATE")
        pedal.midi(cc(1, 20, 127), "CHOCOLATE")
        until(lambda m: m.get("ev") == "midi_in" and m["value"] == 127, "midi_in while learning")
        self.assertEqual(pedal.bypassed, was)
        send({"op": "midi_watch", "on": True})              # learning over
        send({"op": "get", "what": "midi"})
        until(lambda m: m.get("ev") == "midi", "midi")
        pedal.midi(cc(1, 20, 0), "CHOCOLATE")
        pedal.midi(cc(1, 20, 127), "CHOCOLATE")
        self.assertNotEqual(pedal.bypassed, was)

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
