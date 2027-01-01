# melon-pedald 0.6 (test version)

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
LED: on while the effect is on, blinking in the tuner, a short flash on a clip. Pins (BCM): encoders `6:13:18,16:17:19,22:23:20,26:27:21` (A:B:push), footswitch 12, LED 14;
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

**Melon Player block (`software/melon-player`, `player.py`):** a chain block that plays one of the recorder's takes
**once** or **in a loop** on top of the guitar. Knobs: **Play** (on / off), **Mode** (Once / Loop), **Take** (a file
of the Recordings folder, chosen like a NAM model) and **Level**. Add it from the plugins like any effect: it goes
last (category PLAY), has its on/off, is saved in presets and scenes. See `software/melon-player/README.md`.
- **Footswitches** (app → Setup › Footswitches, saved in hardware.json): footswitch 1 = *Bypass* (default) or
  *Player* (press = play / stop; hold is still the tuner). Footswitch 2 = *Scenes* (default) or *Player* (press =
  play / stop, on the way down so it starts on the beat; hold = switch once ↔ loop). They play the first Melon Player
  block of the chain, and switch it on if it is off.
- **MIDI map actions:** *Player play / stop*, *Player: play once*, *Player: play loop* (both from the top), *Player stop*.
- **App:** Recordings › ▶ on a take (sets the block's Take and plays it), the Player panel there, ▶ beside REC.
- **Play is never saved on** (presets, last sound) and scenes leave it alone: a preset never starts a take, and a take
  that plays keeps playing across presets with the same chain. The tuner and switching the block off stop it.
- A one-shot that ends turns Play off again (the plugin's `playing` output, mod-host `monitor_output`), so the next
  press plays it from the top. Deleting a take moves the others up one place in the list: Player blocks follow.
- The LCD header shows a green **▶ LOOP m:ss** / **▶ PLAY m:ss** while it plays.

**Hardware settings (app → Setup, `hardware.py`, saved in `~/.config/melon-pedald/hardware.json`):**
- **Flip the screen 180°**: for a screen mounted the other way up. melon-display turns each frame; no restart.
- **Knob ← encoder**: for each knob 1–4, which physical encoder turns it, whether it is reversed, and which
  encoder's push switch presses it. **Learn** in the app: turn the knob one click clockwise, then press it.
  While learning, the encoders only report (the sound doesn't change). Fixes wiring mix-ups without soldering.

**Levels (app → Setup → Input & output levels; `level_meter.py`, melon-mix `levels`):**
- **Live IN / OUT meters** (peaks in dBFS, RMS mark) in the app, and optionally in the LCD header (switch in the app).
- **Level check:** press Check, play your hardest for 10 s. The input is judged against **−12 to −6 dBFS peaks**
  ("turn the input gain down about 4 dB"…), the output is checked for clipping, and the sound's loudness is compared
  with the dry guitar (only the moments with playing count). One tap sets the **preset level** to match. The LCD shows
  the meter during the check and the verdict (IN OK / IN HOT / IN LOW…) for a few seconds.
- **Preset level** (dB, −24…+12, saved with the preset) + scene trim = melon-mix's master gain. **Bypass is always
  unity** (the dry guitar), so the interface's output knob and the amp are set once in bypass, by ear.
- With `INPUT_DBU` set (NAM calibration), moving the interface's gain knob changes the calibration: the check says so.

**MIDI controllers (app → Setup → MIDI controllers; `midi_input.py`, `midi_map.py`, `bt_midi.py`):**
- **Every MIDI input at once:** USB controllers and Bluetooth LE MIDI controllers (M-Vave Chocolate / Chocolate Pro,
  Livtra NexFoot…), plugged in or switched on at any time. The LCD shows "MIDI: X connected / disconnected".
- **The NexFoot's knob CCs stay knobs A–D** (only from a port whose name contains "nexfoot", or the client of
  `--midi-port`). Every other Program / Control Change goes through the **MIDI map**
  (`~/.config/melon-pedald/midi.json`): next / previous preset (empty slots skipped, wraps), load preset N, scene A–D,
  bypass toggle / on / off, next / previous scene, a block on / off (by plugin, wherever it is in the chain, or by
  position), **a plugin parameter that follows the CC** (expression pedal, with a from-to range, reversible) or switches
  between two values, a pedal knob, next knob page, next block, tuner, recording, player. A rule can be for one channel and/or one controller; CC rules fire on **press** (value
  goes to ≥ 64), **release** or **every message** (latching switches that send 127 / 0 on alternate presses).
  A Program Change that no rule takes follows the **Program Change setting** (Setup: chain preset / plugin preset /
  scene / off), so the map starts empty. Empty presets are never loaded from MIDI (no blank chain mid-song).
- **Bluetooth:** the app scans (`bluetoothctl`), **Add** connects and remembers a controller
  (`~/.config/melon-pedald/bt_midi.json`); the pedal reconnects saved ones by itself when they're switched on (tries
  again after 10 / 20 / 40 / 60 s while they're off). The phone app stays connected at the same time: the Pi is the
  app's peripheral and the controllers' central. BlueZ turns a controller into an ALSA MIDI port named after it
  (`aconnect -i`). Needs the `bluetooth` group for melon-pedald (the service file has it).
- **Channel and MIDI OUT (`midi_output.py`):** the pedal can have **its own MIDI channel** (1-16; default any): it then
  ignores every other channel, the NexFoot's knobs included, and sends those messages on, unchanged, to **MIDI OUT**: a USB MIDI
  interface, or the V2 jack. So one Bluetooth controller can drive a chain, e.g. Melon Pedal (channel 1) → Fractal VP4
  (2) → BOSS SY-200 (3). Notes, aftertouch, CC, PC, pitch bend, clock and transport pass; system exclusive and active
  sensing don't. With channel "any" everything goes out. The pedal sends nothing of its own.
  Set it in the web page or app (MIDI), or on the pedal: MIDI map → **Channel & OUT**. Saved in hardware.json.
  - **Next pedals:** each on its own channel (not OMNI), MIDI thru on. VP4: MIDI Thru On, Send MIDI PC Off.
  - **V2 jack:** `dtoverlay=uart3` in `/boot/firmware/config.txt`, J_THRU jumper on Pi TX (the MIDI IN position never
    carries Bluetooth), and re-run `software/system/install.sh` (the service needs the `dialout` group). Not tried on hardware yet.
- **On the pedal:** browser (hold D) → press B until **MIDI map**: turn A = move, press D = edit or add. In the editor
  press a button on the controller to fill in the message (it does nothing else meanwhile), turn A = line, turn D =
  change it, press D = save, press C twice = delete, press A = cancel (`midi_edit.py`). The app shows the same map.
- The list (pedal and app) ends with the **built-in** assignments, shown but not editable: the NexFoot's knobs and what
  Program Changes without a rule do.
- When two rules take the same message the first one in the list wins; the other is shown as "not used".
- **Last message** on the app's MIDI screen shows what a button sends (type, number, value, channel, controller).

**Browser:** turn A = move · press A = back · press B = presets → plugin presets → plugins → audio I/O → MIDI map → games (→ HDMI) · press D = load.
The **HDMI** tab starts and stops a desktop on a monitor; it is there when `software/melon-desktop` is installed.
In the **plugins** tab: turn B = maker · turn C = type (fuzz, drive, amp, ...) · press D = replace the selected block · press **C = add as a new block**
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

## Backlog features (0.6, 2026-12)

Not tested on a Pi yet. See `docs/optimization-backlog.md` for the background of each one.

- **melon-mix** (`software/melon-mix`, C, optional): the output stage. The chain feeds one of its two sides;
  it feeds the outputs. Without it everything works as before (chain straight to the outputs). It brings:
  - **Seamless preset changes:** a preset with other plugins is built *beside* the one that plays (chain
    blocks use mod-host instances 0-9 and 12-21), fed into melon-mix's other side and crossfaded in 20 ms,
    0.6 s later when the new chain has NAM / IR files to load. Then the old chain is removed. Only when both
    chains together fit the DSP limit; otherwise the old way (a short gap). The split cab (Right) follows the
    new chain at once.
  - **Clip indicator:** input or output peaks ≥ 0.98 of full scale: LED flash, **CLIP IN / CLIP OUT** in the
    LCD header, ev `clip` for the app; counts in `dsp.clips`.
  - **Scene level trim** (below).
- **Scenes** (`scenes.py`): four snapshots A-D inside a chain preset: every block's values and on/off plus a
  level trim (−24…+12 dB, melon-mix). Recall at once or ramped over 0.1-10 s (continuous controls move, lists and
  switches jump, blocks switch on at the start and off at the end). Files are not part of scenes. Saved with the
  chain preset; a recalled scene is not an edit (EDITED compares against it). The app's scene bar saves and
  recalls; on the pedal **footswitch 2** (`--gpio-footswitch2 7` on the V2 two-switch lid): press = next scene,
  hold = previous; `--gpio-led2` = LED on while a scene is in use. The LCD header shows the scene letter.
- **Trails:** a delay or reverb switched off (block off, or by a scene) stops getting the input but keeps
  sounding for 8 s while the dry signal goes around it, then is bypassed. Off in the app (Setup › Trails).
  Global bypass never rings.
- **Melon NAM gain staging** (`levels.py`, needs the melon_plugins gain-staging build): the pedal sets Melon NAM's
  *Interface Level* from `INPUT_DBU` in `/etc/melon-pedal/audio.d/<card>.conf` (dBu at the input jack for
  0 dBFS: measure it), switches *Input Calibration* on when that is known, and *Calibrated Out* on for a NAM
  block followed by another NAM block. These three are hidden from the knobs and never make a preset EDITED.
- **DSP timing stats** (`chain.DspMeter`): worst load, close calls (≥ 90 %), late callbacks (xruns) and the longest
  one, the JACK period; since the start or `dsp_reset`. In `dsp.timing`; the app's Chain tab shows them.
- **Lower latency:** the app's Audio › Buffer writes `/etc/melon-pedal/user.d/<card>.conf` (PERIOD, NPERIODS;
  melon-audio reads it over audio.d) and restarts JACK (polkit rule from `install.sh`); the sound comes back.
- **MIDI Program Change** (any channel, from the same MIDI port as the knobs): `chain` (PC n = preset n + 1, the
  default), `plugin` (PC n = plugin preset n of the selected block), `scene` (PC n = scene n mod 4) or `off`;
  app: Setup › MIDI. Saved in hardware.json.
- **TONE3000** (`tone3000.py`): the app signs in and picks a model; the pedal downloads it itself over its
  Wi-Fi into `/data/media/NAM|IR/TONE3000/<tone>/<model>.<ext>` (the token is only sent to tone3000.com and never
  stored). A hidden `.tone3000.json` per library remembers tone / model ids; chain presets store them per file
  (`t3k`), so when a preset's file is missing the state lists it under `missing` and the app can fetch it again.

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

## Web interface (`web_server.py`, `web_auth.py`, `web/`)

Open **http://melon-pedal.local:8080** in a browser on the same network (or the pedal's IP address: the app shows both
under Setup › Web interface). Username **melon**, first password **melon**. Pages: Sound (chain, knobs, plugin presets,
scenes, level), Presets, MIDI (the MIDI map with learn, Bluetooth controllers), Recordings (record, download, player)
and Setup (audio, levels, footswitches, screen, knobs, split output, password). It stays in step with the pedal, the
app and other browsers.

- **On a phone:** the page fits small screens and can go on the Home Screen. iPhone: open it in Safari, Share › *Add to
  Home Screen*; it opens full screen like an app and asks for the login once more. The phone must be on the pedal's network.
- **Password:** change it on the Setup page (asks for the current one) or in the app (doesn't, so that is the way back
  in when it is forgotten). Other browsers are signed out. Stored as a salted hash in `~/.config/melon-pedald/web.json`;
  deleting that file and restarting goes back to melon / melon.
- **Plain HTTP:** the password and everything else cross the network unencrypted. Use it on networks you trust, don't
  forward the port to the internet and don't reuse a password. Wi-Fi settings and TONE3000 downloads are only in the app.
- `--web-port 0` in `PEDALD_ARGS` switches it off, another number moves it. No extra packages, no build step.
- Try it without a pedal: `python3 -m melon_pedald --fake --stdin --no-gpio --no-lcd --lv2-dir ../../other_lv2`

## Remote API (phone app over Bluetooth)

The controller listens on **127.0.0.1:5601** (local only) for apps: one JSON object per line.
The Bluetooth bridge `software/melon-ble` forwards the phone's lines to it; the web UI can use the same API later.
Every LCD update also goes to the connected apps, so knob turns show up on the phone and phone edits show
up on the LCD (with the value pop-up). After a phone changes a parameter on the current page, that knob
has to "pick up" the new value again. Protocol: top of `melon_pedald/remote.py`.
`--remote-port 0` turns it off. Test it on the Pi without a phone: `python3 ~/melon-ble/melon_remote_cli.py`
(chain commands: `plugins`, `add i [pos]`, `rm b`, `move b to`, `on b`, `off b`, `sel b`).
