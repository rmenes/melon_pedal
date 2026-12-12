# melon-pedald 0.5 (test version)

Controls a **multi-FX chain** of LV2 plugins in mod-host (up to 10 blocks in series, see
`docs/multifx-design.md`) with a Livtra NexFoot (USB MIDI), the LCD and the phone app.
Standard library only - no pip packages needed (`python3-jack-client` is optional, for the live DSP meter).

The knobs, the LCD and the app's Sound screen always work on the **selected block**.

| NexFoot | Turn | Press | Hold (0.7 s) |
|---|---|---|---|
| A | parameter 1 of the page | bypass the whole pedal | |
| B | parameter 2 | next page (wraps around) | **select the next block** |
| C | parameter 3 | **selected block on/off** | **save preset** |
| D | parameter 4 | next plugin in the selected block | **preset / plugin browser** |

**The pedal's own controls (GPIO, `gpio_input.py`):** encoders 1–4 work like NexFoot knobs A–D in the table above
(turn, press, hold). They are relative: no pick-up, one click = one step (100 clicks end to end, up to 4× when turned fast),
one option per click on lists and switches. Footswitch: press = bypass the whole pedal; **hold (0.7 s) = tuner** with the output muted (Melon Tuner on its own
mod-host instance, fed from the input; encoder 1 = tuning; press the footswitch or any knob to leave).
LED: on while the effect is on, blinking in the tuner. Pins (BCM): encoders `6:13:18,16:17:19,22:23:20,26:27:21` (A:B:push), footswitch 12, LED 14;
change with `--gpio-encoders`, `--gpio-footswitch`, `--gpio-led` (0 = none), or `--no-gpio`. Needs `python3-gpiozero`.
The NexFoot and the GPIO controls can be used at the same time.

**Recorder (`recorder.py` + `rec_worker.py`, app: ● Record under the bypass button):** records what goes to the outputs, as heard,
into `/data/media/Recordings/take-0001.wav`, `take-0002.wav`… (24-bit WAV at the JACK rate; `--rec-dir` to change;
`~/Recordings` when `/data/media` isn't there). Chain / preset changes during a take are recorded as heard. The LCD
header shows a red **REC m:ss**. The recording runs as its own process (`python3 -m melon_pedald.rec_worker`, JACK
client `melon_rec`) with python3-jack-client + numpy (jack-capture is not packaged for Debian Trixie). The WAV header
is rewritten and flushed after every block, so a take cut by a power loss stays valid. Get the files with SFTP or the
SMB share (`\\melon-pedal\Melon\Recordings`). Stops by itself (with a message) if JACK restarts; refuses to start
with < 500 MB free. Log of the last take: `/tmp/melon-rec.log`.
**Download in the app (`rec_server.py`):** Record bar → **Takes ›** lists the takes over Bluetooth; **Download** fetches one
over **Wi-Fi** (Bluetooth is far too slow for audio) into the phone's Downloads/MelonPedal, then **Share**. The pedal serves
only the Recordings folder, read-only, on port 5602 (`--rec-http-port`, 0 = off), under a random token the app gets over
Bluetooth. **Works only when the phone and the pedal are on the same Wi-Fi network.** **Delete** (with a confirmation) removes a take from the pedal over Bluetooth (not the one being recorded; downloaded copies stay on the phone).

**Hardware settings (app → Setup, `hardware.py`, saved in `~/.config/melon-pedald/hardware.json`):**
- **Flip the screen 180°**: for a screen mounted the other way up. melon-display turns each frame; no restart.
- **Knob ← encoder**: for each knob 1–4, which physical encoder turns it, whether it is reversed, and which
  encoder's push switch presses it. **Learn** in the app: turn the knob one click clockwise, then press it.
  While learning, the encoders only report (the sound doesn't change). Fixes wiring mix-ups without soldering.

**MIDI controllers (app → Setup → MIDI controllers; `midi_input.py`, `midi_map.py`, `bt_midi.py`):**
- **Every MIDI input at once:** USB controllers and Bluetooth LE MIDI controllers (M-Vave Chocolate / Chocolate Pro,
  Livtra NexFoot…), plugged in or switched on at any time. The LCD shows "MIDI: X connected / disconnected".
- **The NexFoot's knob CCs stay knobs A–D** (only from a port whose name contains "nexfoot", or the client of
  `--midi-port`). Every other Program / Control Change goes through the **MIDI map**
  (`~/.config/melon-pedald/midi.json`): next / previous preset (empty slots skipped, wraps), load preset N,
  **Preset = program number** (PC 0 = 1-01 … PC 23 = 4-06; the default rule), bypass toggle / on / off. A rule can be
  for one channel and/or one controller; CC rules fire on **press** (value goes to ≥ 64), **release** or **every
  message** (latching switches that send 127 / 0 on alternate presses). Empty presets are never loaded from MIDI
  (no blank chain mid-song).
- **Bluetooth:** the app scans (`bluetoothctl`), **Add** connects and remembers a controller
  (`~/.config/melon-pedald/bt_midi.json`); the pedal reconnects saved ones by itself when they're switched on (tries
  again after 10 / 20 / 40 / 60 s while they're off). The phone app stays connected at the same time: the Pi is the
  app's peripheral and the controllers' central. BlueZ turns a controller into an ALSA MIDI port named after it
  (`aconnect -i`). Needs the `bluetooth` group for melon-pedald (the service file has it).
- **Last message** on the app's MIDI screen shows what a button sends (type, number, value, channel, controller).

**Browser:** turn A = move · press A = back · press B = presets → plugins → audio I/O · press D = load.
In the **plugins** tab: press D = replace the selected block · press **C = add as a new block**
(it goes to its category's place: Gate → Pitch/Synth → Comp → Drive → Amp → Cab → Mod → Delay → Reverb → EQ).
**Save:** turn A = cursor · turn B = letter · turn C = slot (24 slots, 4 banks of 6) · press D = save · press A = cancel.

If a knob does the wrong thing, check which CC it really sends with
`aseqdump -p "Nexfoot MIDI:1"` and pass them in A,B,C,D order: `--press-cc 21,25,26,27`, `--turn-cc 57,68,74,89`.
The NexFoot sends value 0 when a knob is pressed and 127 when it is released; for a controller that does the opposite, add `--press-high`.

Presets are kept in `~/.config/melon-pedald/presets.json` (change with `--presets`).

**Audio I/O** (third browser tab, also in the app under **Audio**): which inputs and outputs of the interface
the pedal uses. Inputs: mono `In k` (feeds both sides of the chain) or stereo pairs `In 1+2`, `In 3+4`…;
outputs: stereo pairs `Out 1+2`… or mono `Out k`. Press D on a row to use it: instant (only the JACK links
change), and remembered per interface in `~/.config/melon-pedald/audio-ports.json`, so each interface keeps its
own choice. `--capture` / `--playback` on the command line still win.

**Last sound:** the live sound (chain, values, selected block, bypass, and the preset it came from, unsaved edits included)
is saved to `~/.config/melon-pedald/state.json` a couple of seconds after it changes. When the controller restarts
(audio interface plugged in or removed, crash, reboot) it comes back exactly as it was. `--preset N` or `--plugin X`
start with that instead; `--state ''` turns this off.
`--preset 3` starts with preset 3. The screen shows **EDITED** when you change a loaded preset.

Knobs "pick up" a parameter once they pass its current value (no jumps);
the terminal tells you which way to turn.

## Run on the Pi

Session 1 - JACK (Momix or iOne):

    jackd -d alsa -d hw:MomixCab -r 48000 -p 256 -n 3

Session 2 - mod-host in socket mode (not `-i`):

    unset DISPLAY
    mod-host -n -p 5555

Session 3 - the controller:

    cd ~/melon-pedald
    python3 -m melon_pedald --list          # plugins and parameters
    python3 -m melon_pedald                 # start (first Melon plugin)
    python3 -m melon_pedald --plugin chorus

Options: `--capture system:capture_2` (other input), `--midi-port "Nexfoot MIDI:1"` (the controller whose knob
CCs are knobs A-D; every MIDI input is read),
`--match ""` (all LV2 plugins, not just Melon), `-v` (show mod-host commands),
`--fake --stdin` (test without mod-host or controller).

## Multi-FX chain

- Every block is its own mod-host instance (`effect_0` … `effect_9`); the blocks are connected in series.
  Moving a block only changes the JACK connections. At start the controller removes instances left by an
  earlier run.
- Block on/off = mod-host's bypass of that instance. Global bypass (press A) bypasses every block.
- **DSP limit:** before a block is added (or the selected block gets another plugin), the predicted load is
  `1.1 + 1.1 × sum of the block costs` (blocks that are off count too). Over **85 %** the change is refused
  with a message (and a tip to set Melon NAM's Model Size to Light). Costs come from `dsp_bench.py`'s
  `plugin_costs.json` (`/data/plugin_costs.json`, else `~/plugin_costs.json`, or `--costs FILE`); plugins
  that were never benched count 10 %. Melon NAM: 41 % Full, 9 % Light, ~1 % without a model.
- With `python3-jack-client` installed the controller also reads the live JACK load (client `melon-dsp`):
  it is used for the limit too, shown in the app, and a block that causes overload or xruns within 1.5 s
  of being added is removed again. `--no-dsp-meter` turns it off.
- **Presets** (version 2) store the whole chain: plugins, values, files, on/off and the selected block.
  Version 1 presets load as a chain of one block. Loading a preset with the same plugins in the same order
  only sends the values (no gap); otherwise the chain is rebuilt.
- Test without a Pi: `python3 -m unittest tests/test_chain.py -v` (fake plugins and a fake mod-host).

## Split output (optional)

Left = the chain as it is, Right = the chain + **Melon Cab** — e.g. left into a guitar amp, right to the desk or
headphones. Off by default; switched on and set up in the app (Audio › Split). See `melon_pedald/split.py`.

- The cab is its own mod-host instance (`effect_10`, `chain.SPLIT_INST`), outside the chain: presets don't
  change it. The chain's left output feeds Out L and the cab; the cab feeds Out R.
- Needs Melon Cab installed and a **stereo output pair**. With a mono output the setting is kept but the cab is
  unloaded (and comes back with a pair). It stays on while the pedal is bypassed.
- Its DSP cost counts in the predicted load and the 85 % limit (switching it on is refused when it doesn't fit).
- Settings (on, the cab's values, the IR file) live in `~/.config/melon-pedald/split.json`.

## LCD

The pedal state goes to the `melon-display` service (`software/melon-display`), which draws it on
the 2" screen: plugin, page, the 4 knob parameters, value pop-up when a knob moves, BYPASS bar,
GraphicEQ band graph. Install that service once; then just run the controller as usual.
`--no-lcd` turns this off. If the display service isn't running, the controller works as before.

## Melon Tuner

Page 1 is the tuner screen: needle, note, cents and Hz, the strings of the selected tuning,
and the output state (**LIVE**, **MUTED** or **BYPASS**). Knob 1 turn = *Mute when engaged*,
press A = bypass (the tuner keeps reading in bypass). Push 2 = settings (tuning, reference,
threshold, smoothing, output). Defaults: chromatic, A4 = 440 Hz.

The reading comes from the plugin's read-only `readout` parameter (detected Hz), which mod-host
passes to its **feedback port** (`mod-host -f 5556`; the controller uses `--port` + 1,
change with `--feedback-port`). The log says `tuner: readings arriving from mod-host` once it works.

## Remote API (phone app over Bluetooth)

The controller listens on **127.0.0.1:5601** (local only) for apps: one JSON object per line.
The Bluetooth bridge `software/melon-ble` forwards the phone's lines to it; the web UI can use the same API later.
Every LCD update also goes to the connected apps, so knob turns show up on the phone and phone edits show
up on the LCD (with the value pop-up). After a phone changes a parameter on the current page, that knob
has to "pick up" the new value again. Protocol: top of `melon_pedald/remote.py`.
`--remote-port 0` turns it off. Test it on the Pi without a phone: `python3 ~/melon-ble/melon_remote_cli.py`
(chain commands: `plugins`, `add i [pos]`, `rm b`, `move b to`, `on b`, `off b`, `sel b`).
