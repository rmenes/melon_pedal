<p align="center">
  <img src="docs/images/readme/banner.webp" alt="Melon Pedal: a Raspberry Pi in a stompbox = a Melon multi-FX" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/melon--pedald-0.6-FF5D73" alt="melon-pedald 0.6">
  <img src="https://img.shields.io/badge/Raspberry_Pi_4-Pi_OS_Lite_64--bit-4CB35A" alt="Raspberry Pi 4, Raspberry Pi OS Lite 64-bit">
  <img src="https://img.shields.io/badge/LV2-JACK_·_mod--host-1E3A2B" alt="LV2 plugins on JACK and mod-host">
  <img src="https://img.shields.io/badge/V1_PoC-working-FFB547" alt="V1 proof of concept working">
</p>

<p align="center">
  <b>A guitar multi-FX pedal with a Raspberry Pi inside.</b><br>
  Melon Pedal chains the <a href="https://github.com/rmenes/melon_plugins">Melon Plugins</a> (drives, NAM amps, cabs,
  modulation, delays, reverbs, synths) and puts them<br>under four knobs, one or two footswitches, a small screen, a
  phone app and a web page.
</p>

<p align="center">
  <a href="https://www.tone3000.com"><img src="docs/images/readme/tone3000-logo.png" alt="TONE3000" height="32"></a><br>
  <b>Integrated with <a href="https://www.tone3000.com">TONE3000</a>:</b> sign in from the phone app to browse a huge community library of<br>
  Neural Amp Modeler (NAM) captures and IRs of real analog gear and send them straight to the pedal,<br>
  which downloads them itself; a preset whose TONE3000 file is missing fetches it again.
</p>

<br>

<p align="center">
  <img src="docs/images/readme/hero-v1.webp" alt="Render of Melon Pedal V1: the green proof-of-concept box with four knobs, a 2-inch screen and a footswitch, next to its USB audio interface" width="88%">
</p>

> [!NOTE]
> **Where it stands (December 2026):** the software runs on a Pi 4 with a USB audio interface: chain, presets, scenes,
> seamless preset changes, screen, MIDI, recording and the phone app with TONE3000. The **V1 proof of concept** is built
> and working; it runs too hot in its closed box (80–83 °C at idle), so a taller case and a heatsink are on the way.
> V2 (HiFiBerry wedge with a 3.5" touch screen and two footswitches) is a design ready for a fit-check print, V3 (floor unit) a concept.
> The pictures of the three versions are product renders, not photos.

## ✨ New in December 2026

<p align="center">
  <img src="docs/images/readme/web-sound.webp" alt="Web interface, Sound page: the chain with Gx Tube Screamer, Gx Delay Stereo, Gx Reverb Stereo and Melon Player, the sliders of the selected block, and the scenes" width="88%">
</p>

- **🌐 Web interface:** edit the pedal from any browser on the same network, at `http://melon-pedal.local:8080`: sound,
  presets, MIDI, recordings and setup. It has a phone layout and can sit on the Home Screen like an app. The first login
  is melon / melon; change the password on the page or in the Android app.
- **🔁 Player / looper block:** record a take, then play it back once or in a loop. It is a block of the chain like any
  effect, with its own level, and a footswitch or a MIDI button can start and stop it.
- **🎹 MIDI mapping editor:** give any incoming CC or Program Change a job, on the pedal's screen, in the app or in the
  browser: a parameter on an expression pedal, a block on / off, presets, scenes, tuner, recording. Press the button on
  your controller and the pedal fills in the message.
- **🧰 More plugins, sorted:** next to the Melon Plugins, the pedal runs Guitarix, **GxPlugins** (42 pedal and amp models),
  **ToobAmp** (27 plugins), TAP, Poly and others. Lists are grouped by **maker and type**, on the pedal, in the app and
  in the browser.
- **🎸 Synths played from the guitar:** Melon Monolithic Synthesis follows your notes and sends them as MIDI to a synth
  block (mda JX10, DX10 FM, ePiano, Piano). Hear the synth alone or with the guitar. One note at a time, no chords.
- **🎮 Games and a game controller:** small games on the pedal's screen, the optional Melon Arcade (NES, SNES, Genesis), and
  a USB game controller that also drives the pedal's menus.

<table>
<tr>
<td width="33%"><img src="docs/images/readme/lcd-plugins.webp" alt="Plugin list on the pedal: maker GxPlugins, type Fuzz, Gx Sun Face selected"></td>
<td width="33%"><img src="docs/images/readme/lcd-midi-map.webp" alt="MIDI map on the pedal: five mappings, such as CC 20 for the next preset"></td>
<td width="33%"><img src="docs/images/readme/lcd-midi-edit.webp" alt="Editing a mapping: Dirt, parameter Mix, from 0 to 80 percent"></td>
</tr>
<tr>
<td align="center"><sub>Plugins by maker and type</sub></td>
<td align="center"><sub>MIDI map</sub></td>
<td align="center"><sub>A parameter on an expression pedal</sub></td>
</tr>
</table>

> [!IMPORTANT]
> **Where to get it:** the player block is on `main`. The rest is on its way there through
> [PR #16](https://github.com/rmenes/melon_pedal/pull/16) (plugin makers, games, controller),
> [#22](https://github.com/rmenes/melon_pedal/pull/22) (web interface, MIDI editor),
> [#23](https://github.com/rmenes/melon_pedal/pull/23) (GxPlugins, ToobAmp, lists by type) and
> [#24](https://github.com/rmenes/melon_pedal/pull/24) (synths). The new plugin packs and the synths haven't been tried on
> the Pi yet.

## 🍉 What you get

<table>
<tr>
<td width="50%" valign="top">

**A real multi-FX chain**<br>
Up to **10 blocks** in series. Each new block lands at its place (gate → pitch → comp → drive → amp → cab →
mod → delay → reverb → EQ), and you can still move it by hand.

</td>
<td width="50%" valign="top">

**It never runs out of breath**<br>
Every plugin's cost was **measured on the Pi**. Before a block goes in, the pedal checks it fits; if not, it says so
instead of crackling on stage.

</td>
</tr>
<tr>
<td valign="top">

**Every Melon Plugin**<br>
19 effects built natively for the Pi, NAM amp captures and cabinet IRs included, plus a tuner on its own
screen.

</td>
<td valign="top">

**Presets, two ways**<br>
**24 chain presets** for whole sounds, and **presets per block** with the plugins' factory presets, in the
same file format as the desktop plugins. It also comes back to your last sound after a restart.

</td>
</tr>
<tr>
<td valign="top">

**A phone app**<br>
Android app over **Bluetooth LE**: build the chain, tweak each block, manage presets, set up Wi-Fi and
the audio inputs and outputs.

</td>
<td valign="top">

**Any USB interface**<br>
Plug in any class-compliant USB audio interface: it is picked up by itself, also when you swap it while
the pedal runs. Pick its buffer size from the app for lower latency.

</td>
</tr>
<tr>
<td valign="top">

**Scenes and seamless switching**<br>
**Four scenes per preset** (values, blocks on/off, a level), at once or with a smooth ramp. A preset with other
plugins is built beside the one playing and **crossfaded**: no gap. Delays and reverbs **ring out** when switched off.

</td>
<td valign="top">

**TONE3000 inside**<br>
Sign in from the app, pick an amp capture or IR, and the pedal **downloads it by itself** over Wi-Fi. NAM captures
with calibration data react like the real gear, at the right level.

</td>
</tr>
</table>

## 🎛️ The chain

<p align="center">
  <img src="docs/images/readme/signal-chain.webp" alt="The default chain: In, Gate, Pitch/Synth, Comp, Drive, NAM amp, Cab, Modulation, Delay, Reverb, EQ, Out. Below, the optional split output: left = chain without cab for a guitar amp, right = chain plus Melon Cab for the desk or headphones" width="100%">
</p>

- **Add block** puts the plugin where its category goes: a synth right after the gate (it tracks best on a clean
  signal), chorus and flanger before the delay, EQ last as a post-EQ.
- **Block on/off is instant.** A preset with the same plugins only sends new values: no gap when you switch.
- **Seamless preset changes:** a preset with other plugins is built beside the one that plays and crossfaded in 20 ms
  (through `melon-mix`, the pedal's small output stage), when both fit the DSP budget.
- **Scenes:** four snapshots A–D per preset, recalled at once or over a ramp of up to 10 s, each with its own level.
- **Trails:** a delay or reverb switched off stops getting the guitar but lets its echoes ring out.
- **NAM gain staging:** calibrated TONE3000 captures get the right input level for your interface, a capture feeding
  another capture (drive into amp) pushes it like the real pedal, and Melon Cab IRs sit at the same level as no cab.
- **DSP guard:** a block counts against the budget even when it's off, so switching it on mid-song can't overload the
  Pi. A full 10-block chain with NAM Light runs at about 60 %.
- **Split output** (optional): left = your chain for a guitar amp, right = the same chain plus Melon Cab for the
  desk, an FRFR or headphones.

<details>
<summary><b>🔌 The 19 plugins on the pedal</b></summary>

| Category | Melon Plugins |
|---|---|
| Gate | Gates of Doom, Simple Gate |
| Pitch / Synth | Shifter, Guitar Synth, Monolithic Synthesis |
| Dynamics | Comp |
| Drive | Dirt, Muffs |
| Amp | NAM (`.nam` captures, Full or Light model size) |
| Cab | Cab (impulse responses) |
| Modulation | Chorus, Flanger, MultiMod (12 machines), Trem |
| Delay | Delay 2290, Multi Delay |
| Reverb | Reverberare |
| EQ | GraphicEQ (10 or 31 bands), Pro EQ |

Melon Rack is not on the pedal (too heavy for a Pi 4); NAM + Cab cover the amp and cabinet.
Measured costs: [DSP budget](docs/dsp-budget.md).

</details>

## 📟 On the pedal

<table>
<tr>
<td width="25%"><img src="docs/images/readme/lcd-chain.webp" alt="Play screen: preset 03 Crunch Lead, the chain strip, and four knob tiles for Melon Dirt"></td>
<td width="25%"><img src="docs/images/readme/lcd-popup.webp" alt="Value pop-up: Drive 62 percent"></td>
<td width="25%"><img src="docs/images/readme/lcd-eq.webp" alt="GraphicEQ page with the four bands on the knobs highlighted"></td>
<td width="25%"><img src="docs/images/readme/lcd-tuner.webp" alt="Tuner screen showing A, in tune"></td>
</tr>
<tr>
<td align="center"><sub>Play: preset, chain strip, the four knobs</sub></td>
<td align="center"><sub>Turn a knob: the value, large</sub></td>
<td align="center"><sub>Big plugins get pages of four</sub></td>
<td align="center"><sub>Hold the footswitch: tuner</sub></td>
</tr>
</table>

| Control | What it does |
|---|---|
| **Footswitch** tap | Bypass the whole pedal |
| **Footswitch** hold | Tuner, output muted (tap to leave) |
| **Footswitch 2** (V2) | Tap: next scene · hold: previous scene |
| **LED** | On = effect on, blinking = tuner, short flash = **clip** (the screen also shows CLIP IN / CLIP OUT) |
| **4 knobs** (push encoders) | The four tiles on screen; push for menus, pages, chain editing and saving |
| **USB MIDI controller** | Presets, blocks on/off and the knobs from your feet (tested with a Livtra NexFoot); Program Change loads a preset, a plugin preset or a scene; other messages through the [MIDI map](#-new-in-december-2026) |

V1 has one footswitch on purpose, V2 has a second one for scenes: blocks and presets change from the knobs, the app or
MIDI. Either footswitch can start and stop the player instead (**Setup › Footswitches** in the app).
Screen design: [LCD design](docs/lcd-gui-design.md).

### 🎨 Nine melon themes

The screen comes in **nine colour themes, one per melon** of the Melon branding: Watermelon (the original look),
Canary Melon, Honeydew, Cantaloupe, Santa Claus Melon, Charentais Melon, Blood Melon, Gothic Melon and Synthwave Melon.
Pick one in the app (**Setup › Screen theme**); the pedal keeps it, and even the **boot animation** plays in your melon.
Status colours stay the same in every theme (green = OK / in tune, amber = edited, red = bypass and clip), so the
screen reads the same at a glance whatever the melon.

<table>
<tr>
<td width="55%"><img src="docs/images/readme/lcd-themes.webp" alt="The Play screen in the nine melon themes: Watermelon, Canary Melon, Honeydew, Cantaloupe, Santa Claus Melon, Charentais Melon, Blood Melon, Gothic Melon, Synthwave Melon"></td>
<td width="45%"><img src="docs/images/readme/boot-themes.webp" alt="The melon boot animation in each of the nine themes, Synthwave with an outrun sky and neon grid"></td>
</tr>
<tr>
<td align="center"><sub>The Play screen in every melon</sub></td>
<td align="center"><sub>Boot animation: a 2.4 s intro, then a loop until the pedal is up</sub></td>
</tr>
</table>

New melons in the branding become new themes. How: [LCD design §3.1](docs/lcd-gui-design.md#31-themes-2026-12-12) ·
[melon-display](software/melon-display/README.md#themes-and-boot-animation).

## 📱 The phone app

The **Melon Pedal** Android app (Kotlin, Jetpack Compose) talks to the pedal over Bluetooth LE, so it works on stage
without any network:

- **Chain:** drag to reorder, tap to switch blocks on and off, add from a list with a cost bar, live DSP meter.
- **Sound:** every control of the selected block, its plugin presets, NAM models and IRs from the pedal's library.
- **Presets:** load, save, rename; tap an empty slot to start a new sound there.
- **Audio:** inputs (mono or stereo pairs) and outputs of multi-channel interfaces, remembered per interface; the split
  output.
- **Wi-Fi:** join a network, see the pedal's address and the `ssh` command. Works even with no audio interface plugged in.
- **One line under the bypass button:** record what you hear (● REC, then the running time), scenes A–D (tap to recall,
  long press to save), ⚙ for the scene ramp and level, and the recorded takes (download or delete over Wi-Fi).
- **TONE3000:** sign in, browse your favorites, downloads, trending or the whole catalog, and send a capture or IR to the
  pedal. A preset whose TONE3000 file is missing can fetch it again.
- **DSP card:** live load, temperature, and timing stats (worst load, close calls, late callbacks) to find the smallest
  buffer your chain holds; **Audio › Buffer** changes it. A red CLIP badge shows when the input or output clips.
- **Setup:** knob wiring, screen flip, **screen theme** (with a boot-animation preview on the LCD), what MIDI Program
  Change does, trails on/off.

Source: [`software/android-app/`](software/android-app/).

## 🧩 Three versions

<table>
<tr>
<td width="33%" align="center"><img src="docs/images/readme/v1.webp" alt="Render of V1: one footswitch, four knobs, 2-inch screen, USB audio interface beside it"><br><b>V1 · Proof of concept</b><br><sub>Pi 4 + any USB interface · 2.0" screen<br>72 × 120 × 50 mm · USB-C power<br><b>working · cooling next</b></sub></td>
<td width="33%" align="center"><img src="docs/images/readme/v2-touch.webp" alt="Render of V2: sloped green box with two footswitches, four knobs and a 3.5-inch touch screen level with the top, showing the preset Crunch Lead"><br><b>V2 · HiFiBerry wedge</b><br><sub>HiFiBerry DAC2 ADC Pro + own I/O board<br>3.5" touch screen · relay true bypass · MIDI<br>100 × 148 mm · 2 footswitches<br><b>design ready</b></sub></td>
<td width="33%" align="center"><img src="docs/images/readme/v3.webp" alt="Render of V3: floor unit with four footswitches, 5-inch screen, four knobs and an output section"><br><b>V3 · Floor unit</b><br><sub>Pi 5 · 6 in / 8 out · 5" touch screen<br>4 footswitches · balanced XLR · battery<br><b>concept</b></sub></td>
</tr>
</table>

<details>
<summary><b>📐 Side by side</b></summary>

| | V1 · Proof of concept | V2 · HiFiBerry wedge | V3 · Floor unit |
|---|---|---|---|
| Size | 72 × 120 × 50 mm | 100 × 148 mm, 40 → 65 mm high | ≈ 240 × 170 mm, 45 → 70 mm |
| Audio | Any class-compliant USB interface (tested: Audient Sono, Momix) | HiFiBerry DAC2 ADC Pro + I/O board: Hi-Z buffers, relay true bypass, MIDI | 6 in / 8 out board: guitar, AUX (combo XLR/TRS), FX loop, amp outs, balanced XLR + TRS outs, headphones |
| Screen | 2.0" ST7789 | 3.5" touch (Waveshare ESP32-S3-Touch-LCD-3.5B, 480 × 320) | 5" touch (Pi Touch Display 2, 1280 × 720) |
| Controls | 4 knobs + 1 footswitch | 4 knobs + 2 footswitches (bypass, scenes); a one-footswitch lid is also available | 4 knobs + 4 footswitches, output section (volume, bass, mid, treble), 2 expression inputs |
| Power | USB-C | USB-C, 5 V / 3 A | 9 V supply or battery (4 × 18650) |
| CAD / renders | [usb-audio](hardware/enclosure/usb-audio/README.md) | [hifiberry-wedge](hardware/enclosure/hifiberry-wedge/README.md) (printable STLs) | [v3-floor](hardware/enclosure/v3-floor/README.md) (renders only) |

<p align="center"><img src="docs/images/three-versions.png" alt="The three versions to scale" width="80%"></p>

More: [product versions](docs/product-versions.md).

</details>

## 🚀 Run it on a Pi

1. **Raspberry Pi OS Lite (64-bit)** on a USB stick or SD card, hostname `melon-pedal`, SSH on.
2. **Plugins:** build and install the Melon Plugins natively on the Pi →
   [`software/plugins/`](software/plugins/README.md) (first build ≈ 30 min).
3. **Controller and services:** clone this repository on the Pi, copy `software/melon-pedald` to `~/melon-pedald` and
   install the boot services → [`software/system/`](software/system/README.md). JACK → mod-host → controller, screen and
   Bluetooth start on their own. With `sudo apt install libjack-jackd2-dev` first, the installer also builds
   [`melon-mix`](software/melon-mix/README.md) (seamless preset changes, scene level, clip indicator).
4. **Plug in** a class-compliant USB interface (turn its direct monitoring off) and play.

> [!TIP]
> No screen or knobs yet? Everything works from the phone app and a MIDI controller: the hardware can come later.

**NAM models, IRs and presets:** put them in folders `put_NAM_here` / `put_IR_here` / `put_PRESETS_here` on any USB stick
and plug it in; the pedal copies them over. An empty `get_PRESETS_here` folder gets the pedal's plugin presets back, for
the computer. Or fetch captures straight from TONE3000 in the app.

**Optional:** `software/system/setup-readonly.sh` keeps your data on a `/data` partition and makes the system read-only,
so pulling the plug can't damage it.

<details>
<summary><b>🛠️ Everyday commands</b></summary>

| What | Command |
|---|---|
| Controller log | `journalctl -u melon-pedald -f` |
| JACK / mod-host messages, xruns | `journalctl -u melon-jack -u melon-modhost -f` |
| melon-mix (output stage) | `journalctl -u melon-mix -f` |
| CPU temperature | `vcgencmd measure_temp` |
| Status | `systemctl status melon-jack melon-modhost melon-pedald` |
| Which audio interface is used | `/usr/local/lib/melon-pedal/melon-audio list` |
| Restart everything | `sudo systemctl restart melon-pedal.target` |
| Stop, to run things by hand | `sudo systemctl stop melon-pedal.target` |

Settings: `/etc/default/melon-pedal` (interface, buffer, controller options such as `--gpio-footswitch2 7`),
`/etc/melon-pedal/audio.d/<card id>.conf` (buffer, ports and `INPUT_DBU` per interface) and
`/etc/melon-pedal/user.d/<card id>.conf` (the buffer chosen in the app).

</details>

## 🗺️ Status

- [x] Hardware and software architecture, LCD design, Android app
- [x] Multi-FX chain, chain presets, plugin presets, LCD, MIDI, Bluetooth app running on the Pi 4
- [x] Automatic USB audio interface + input/output selection (Audient Sono)
- [x] DSP budget measured on the Pi; split output (amp + cab sides)
- [x] V2 enclosure: wedge, tray + sloped lid (fit-check print, parametric)
- [x] V1 proof of concept assembled and working (knobs, footswitch, tuner, screen)
- [x] Recording (WAV takes, Wi-Fi download in the app)
- [x] 0.6: scenes, seamless preset changes, trails, NAM gain staging, timing stats, clip indicator, MIDI Program Change,
  buffer per interface, TONE3000 in the app, presets on the USB stick, read-only system option (tested on the PoC)
- [x] Screen themes: nine melons from the Melon branding, chosen in the app, with a melon boot animation
- [x] Player / looper: a recorded take as a block of the chain, once or in a loop
- [ ] Merge the December work: web interface, MIDI mapping editor, plugin makers and packs, synth blocks, games
- [ ] **V1 cooling: taller case + heatsink** ← now
- [ ] V2 breadboard prototypes (audio buffers, relays, MIDI, controls), KiCad schematics and PCBs
- [ ] V2 touch screen (ESP32-S3) program; V2 enclosure final
- [ ] V3: audio board, back panel, enclosure
- [ ] Hardware items from the [backlog](docs/optimization-backlog.md): lower height, smaller board, custom HAT

<details>
<summary><b>📚 Documentation</b></summary>

- [V1 wiring](hardware/enclosure/usb-audio/WIRING.md): diagram and pin tables for the V1 build
- [Product versions](docs/product-versions.md): V1 / V2 / V3 and the V3 decisions
- [Hardware architecture](docs/hardware-architecture.md) (v0.5): circuits, GPIO map, power budget, mechanical layout
- [Software architecture](docs/software-architecture.md): OS, JACK + mod-host, `melon-pedald`, LCD, app
- [Multi-FX design](docs/multifx-design.md) and [DSP budget](docs/dsp-budget.md): how many effects fit, measured on the Pi
- [Plugin presets](docs/plugin-presets.md): per-block presets, factory presets, file format
- [LCD design](docs/lcd-gui-design.md): screens, tokens, controls, the melon themes and boot animation
- [USB audio interfaces](docs/usb-interfaces.md): requirements and the Zoom AMS-22 / AMS-24 comparison
- [Datasheets](docs/datasheets/README.md): the 2.0" LCD panel and its module drawing
- [System services](software/system/README.md): install, automatic audio interface, everyday commands, read-only system
- [melon-mix](software/melon-mix/README.md): the output stage (crossfades, scene level, clip meter)
- [melon-pedald](software/melon-pedald/README.md): the controller, its remote API and the 0.6 features
- [Decision log](docs/decisions.md) and [optimization backlog](docs/optimization-backlog.md)
- [Shopping list](hardware/bom/shopping-list.csv)

</details>

<details>
<summary><b>🗂️ Repository layout</b></summary>

| Folder | Contents |
|---|---|
| `docs/` | Architecture, decisions, DSP budget, product versions, backlog, datasheets, images |
| `hardware/bom/` | Shopping list / bill of materials |
| `hardware/enclosure/` | Enclosures and renders, one sub-folder per version |
| `hardware/kicad/` | Circuit boards: I/O board and control board (coming next) |
| `software/melon-pedald/` | The controller: chain, presets, scenes, knobs, MIDI, remote API, TONE3000 downloads |
| `software/melon-mix/` | Output stage (C): preset crossfades, scene level, clip meter |
| `software/melon-player/` | Player / looper block (LV2 plugin, C) |
| `software/melon-display/` | LCD service: screens, melon themes, boot animation |
| `software/melon-panel/` | ESP32-S3 touch screen for V2 (Waveshare 3.5B): screen program, and the service that feeds it over USB |
| `software/melon-ble/` | Bluetooth bridge for the app |
| `software/android-app/` | Android app (Kotlin, Jetpack Compose) |
| `software/system/` | Boot services, `melon-audio` (interface auto-detection), install script |
| `software/plugins/` | Builds and installs the Melon Plugins on the Pi |
| `software/tools/` | DSP bench, cost estimates, factory-preset extraction |
| `distro/` | Live-build config shared with Melon StudioFX |
| `tools/` | Render scripts (enclosures, three versions, UI mock-ups, this page's pictures) |
| `.github/workflows/` | Tests of the pedal software, Android APK builds |

</details>

<details>
<summary><b>🎨 Regenerating the CAD and the pictures</b></summary>

```bash
python3 hardware/enclosure/hifiberry-wedge/make_enclosure.py --preview   # V2 STLs + previews + clearance report
python3 hardware/enclosure/hifiberry-wedge/make_enclosure.py --footswitches 2   # V2 two-footswitch lid (*-2fs files)
python3 hardware/enclosure/hifiberry-wedge/render_concept.py              # V2 renders (~1.5 min per view)
python3 hardware/enclosure/v3-floor/render_v3.py                          # V3 renders (~4 min per view)
python3 tools/make_readme_art.py --renders-only                           # crops of docs/images/renders/ for this page
python3 tools/make_readme_art.py --studiofx ../melon-studiofx --fonts ../melon_plugins/branding/fonts   # this page
```
Needs `numpy`, `scipy`, `matplotlib` and `Pillow`. The pictures of V1, V2 and V3 at the top and under *Three versions* are
product renders kept in `docs/images/renders/`; the CAD renders come from a small NumPy ray marcher (soft shadows,
reflections, printed panel graphics, lit screen).

</details>

## 🍉 The Melon family

<table>
<tr>
<td align="center" width="33%"><a href="https://github.com/rmenes/melon_plugins"><b>Melon Plugins</b></a><br><sub>The effects: VST3 and LV2 for Windows, macOS and Linux</sub></td>
<td align="center" width="33%"><b>Melon Pedal</b><br><sub>The Raspberry Pi pedal with screen, knobs, footswitch and phone app</sub></td>
<td align="center" width="33%"><a href="https://github.com/rmenes/melon-studiofx"><b>Melon StudioFX</b></a><br><sub>The same rig on any laptop, from one USB stick</sub></td>
</tr>
</table>

<p align="center"><br><img src="docs/images/readme/melon-icon-64.png" alt="Melon" width="40"><br><sub>Made with 🍉</sub></p>
