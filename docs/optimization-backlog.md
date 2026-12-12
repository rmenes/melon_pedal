# Melon Effects Pedal — Optimization backlog

Decision (2026-11-17): build the **v0.3 design as-is first** (~100 × 135 × 65 mm body, ~82 mm total height with knobs, HiFiBerry jacks kept). Optimize after the first build reveals the real challenges.

## Status (2026-12-08)

All software items below are **implemented** (branch `feature/backlog`, melon_plugins `feature/gain-staging`),
tested on a PC with a fake mod-host and **waiting for a test on the Pi**. The hardware items (height, width,
custom HAT) stay parked. Each item is marked **Done** with where it lives; details are in
`software/melon-pedald/README.md` ("Backlog features") and `software/melon-mix/README.md`.

| Item | Where | Needs on the Pi |
|---|---|---|
| Seamless preset changes, scene level, clip indicator | melon-mix (new) + melon-pedald | `sudo apt install libjack-jackd2-dev`, re-run `install.sh` |
| Scenes, trails, MIDI PC, timing stats, footswitch 2 | melon-pedald 0.6 | V2 lid: `--gpio-footswitch2 7` in `PEDALD_ARGS` |
| Lower latency (buffer per interface from the app) | melon-pedald + melon-audio + polkit rule | re-run `install.sh` |
| NAM calibration / hand-off / clamp, Cab unity gain | melon_plugins + melon-pedald | rebuild the plugins; `INPUT_DBU` per interface |
| TONE3000 in the app | app + melon-pedald | `TONE3000_CLIENT_ID` in the app build |
| Plugin presets from / to a USB stick | setup-usb-import.sh | re-run `sudo ./setup-usb-import.sh` |
| Read-only root | setup-readonly.sh | a `/data` partition first |
| Release builds | melon_plugins already had them; APK: `.github/workflows/android.yml` | — |

## Ideas parked for later

### Height reduction to Boss height (~58 mm total)
| Change | Saves |
|---|---|
| Desolder unused RCA + 3.5 mm jacks from the HiFiBerry DAC2 ADC Pro (audio is wired via headers) | ~8–10 mm |
| Low-profile knobs (~10 mm instead of ~15 mm) | ~5 mm |
| Tighten clearance between Pi/HAT stack and lid control board | ~8–10 mm |
| **Result** | 47 mm body + 10 mm knobs ≈ 58 mm |

Stack budget for the slim version: floor + standoffs + Pi PCB ~7 mm · HAT on 12 mm spacers ~20 mm · clearance ~3 mm · control board ~12 mm · lid ~3 mm.
Watch-out: less internal air, so verify Pi temperature under full plugin load (vents + optional 30 mm fan).

![Height comparison](images/height-comparison.png)

### Even lower: 40 mm body (checked 2026-11-17, not planned)
Possible only on paper, with ~1–2 mm margin: 2 mm aluminium plate, 3 mm Pi standoffs, HiFiBerry RCA + 3.5 mm jacks desoldered, a flat control board (~10.5 mm below the top). The LCD and knobs 1/3 sit over the HAT, knob 4 (front right; knob 2 before the 2026-12-08 renumbering) ~4 mm above the Pi USB stack. No room for the 30 mm fan; cooling relies on the aluminium plate. Comfortable 40 mm needs a lower stack (CM4/CM5 carrier or a combined custom HAT).
Enclosure: change `H_TOTAL`, `PLATE_T`, `PI_STANDOFF` in `hardware/enclosure/hifiberry-wedge/make_enclosure.py` (v0.2 wedge: `H_FRONT`, `H_BACK`, `PI_STANDOFF`) and check the cross-sections.

### Other possible later optimizations
- Width: a smaller compute board (CM4/CM5 or Pi Zero 2 W) could reach true Boss width (~73 mm).
- Combined custom HAT (codec + front-end + MIDI) to remove the HiFiBerry entirely.

### Automatic USB audio interface support (added 2026-11-23) — Done 2026-11-23
Goal: the pedal recognizes and uses any **class-compliant** USB audio interface automatically, with a manual override menu on the pedal LCD and in the Android app. Fits the current services (`melon-jack` → `melon-modhost` → `melon-pedald`); no architecture change.

**Automatic detection**
1. A udev rule notifies `melon-pedald` when a USB audio device is plugged in or removed. Cards are identified by ALSA name (e.g. `hw:CARD=AMS22`), not by card number, which changes between boots.
2. The daemon reads each card's input/output channel counts and supported sample rates from ALSA.
3. JACK can't switch devices while running, so the daemon restarts `melon-jack` → `melon-modhost`, then reloads the current plugin and preset. Expect a few seconds of dropout; the output is muted during the switch (no relays on the USB build).
4. Device priority: a newly plugged USB interface wins; with none, fall back to the HiFiBerry if present. If the active interface is unplugged, fall back the same way instead of leaving JACK dead.
5. Default routing: input 1 → plugin (mono), or inputs 1 + 2 in stereo mode; plugin → outputs 1 + 2.
6. Per-interface settings (ports, buffer size, periods) are saved in `/data`, keyed by USB vendor/product ID, and restored on reconnect. Needed because interfaces differ (Momix needed 256 × 3; HiFiBerry target 128 × 2).

**Manual menu (pedal LCD + Android app over BLE)**
- Settings → Audio: device, input channel(s), output pair, mono/stereo, buffer size.

**Known limits (to state in the user documentation)**
- Interface hardware switches can't be controlled by software (e.g. Zoom AMS DIRECT MONITOR, LOOPBACK, MUSIC/STREAMING, Hi-Z). The user must set them: direct monitor off, loopback off. Possible extra: warn when the dry input appears to leak into the output.
- Interfaces that need a vendor driver (not class-compliant) are not supported.

### Plugin presets: follow-ups (added 2026-12-08)
Per-block plugin presets are done (2026-12-03, [plugin-presets.md](plugin-presets.md)). Two follow-ups for later:

1. **Done** (`setup-usb-import.sh`: `put_PRESETS_here` in, `get_PRESETS_here` out). **Import from the USB stick.** A `put_PRESETS_here` folder on the media stick, like `put_NAM_here` / `put_IR_here`. On plug-in the pedal copies the `.melonpreset` files into `Presets/<Plugin name>/` (plugin taken from the file's `plugin` attribute; same name = keep both, add a number). The stick needn't stay connected. Optionally the reverse: export the pedal's user presets to the stick, to take them back to the computer.
2. **Done** (setting in the app's Setup: Presets / Plugin / Scenes / Off; default Presets). **MIDI Program Change → plugin preset.** A Program Change loads a plugin preset on the selected block (PC 0 = Default, 1–10 = factory, 11+ = user presets in list order). Optional, off by default, so PC keeps selecting chain presets; a setting on the pedal and in the app chooses which one PC controls.

### Ideas from OpenRig (added 2026-12-08, decided to do later)
[OpenRig](https://github.com/Siryu6/OpenRig) (GPL-3.0-or-later) is an open-source multi-FX for the Raspberry Pi 5 or an x86_64 mini PC: JACK, LV2 through lilv, built-in NAM (NeuralAudio) and IR blocks, a Slint touch UI, and a Buildroot image with signed A/B updates. It's a young project (~40 commits) with no published latency figures, so we take ideas from it, not code (any copied code would have to be GPL). Compared with our design on 2026-12-08. Most of its overlap with us is already done here: scenes (Ardor #4), crossfaded preset changes (Ardor #1), atomic JSON writes (`presets.py`, `state.py`, …), read-only root (Ardor #5), TONE3000 downloads (T3K #6), and NeuralAudio inside Melon NAM. Decision: **adopt these six later**.

1. **Setlists.** An ordered list of presets for a gig, stored as JSON in `/data` next to the presets (written atomically like them). Footswitch / MIDI PC / app step through the setlist instead of the bank, and a setlist can point at a preset *and* a scene. App: a Setlists screen (create, reorder, "play" mode); LCD: setlist name and position in the preset band.
2. **Pedal tempo: tap tempo + MIDI clock sync.** One tempo for the whole pedal, set by tap (footswitch / app / MIDI CC) or followed from incoming MIDI clock, sent to every tempo-aware parameter (delay times, modulation rates). Already listed as "later" in `multifx-design.md` §3; needed for Melon Trem's **Sync**. mod-host gives the plugins no host tempo, so `melon-pedald` writes the time/rate parameters itself.
3. **Looper in melon-mix (decided 2026-12-08: pedal function, not an LV2 plugin).** As a chain block, the loop would be deleted on every preset change (each preset builds a new chain and crossfades to it). It would also cost chain DSP, and record / play / stop would have to be JUCE parameters sent through mod-host. Instead it goes in **melon-mix**, after the A/B crossfade, so the loop keeps playing through preset and scene changes. melon-mix is already real-time safe C (no allocation in the audio thread) and adds no latency. Not the recorder: `rec_worker` is Python, which is fine for writing takes but not for real-time playback.
   - **DSP:** a `loop_core.h` next to `mix_core.h`, tested without JACK like `tests/test_mix.c`. One buffer allocated at startup (e.g. 60 s stereo float at 48 kHz ≈ 23 MB).
   - **Signal path:** record **after the master gain** (what is heard). Mix the playback in **after the master gain too**, so a scene's level trim doesn't change the loop's volume. Loop **both outputs** (out_1 / out_2), so with the split output each side plays back its own version (no-cab to the amp, cab to the desk).
   - **Control:** new UDP commands on `:5603`, e.g. `loop rec`, `loop dub`, `loop play`, `loop stop`, `loop undo`, `loop clear`, `loop level -6`, and loop state/position in a status answer. `melon-pedald` sends them for the footswitches, MIDI and the app (record / overdub / play / stop / undo, level, one-shot mode); the LCD header shows the loop state.
   - **Later:** quantize start/stop to the pedal tempo (item 2). A separate **pre-effects looper** (an LV2 plugin early in the chain, to play one loop through changing effects) only if that use case comes up.
4. **MIDI: any controller, hot-plug, Helix-style map.** Today the controller is one fixed ALSA port (`--midi-port "Nexfoot MIDI:1"`). Pick up any USB MIDI controller when it is plugged in (and again after a replug) without restarting `melon-pedald`, and offer a ready-made map in the Helix style (PC = preset, CC = scenes / block on/off / tap tempo / looper) next to MIDI learn.
5. **Safe updates with rollback (A/B).** The read-only root is done, but updates still mean "make writable, pull, install". Two root partitions (A/B): install the update into the inactive one, boot it once, and go back to the old one by itself if the new system doesn't come up (e.g. RAUC on Raspberry Pi OS). Signed update files. Matters once the pedal is in someone else's hands (V2/V3 in `product-versions.md`).
6. **Plugin store in the app.** Install and update Melon Plugins (and other free LV2 plugins built for the Pi) from a signed catalog instead of `install-melon-plugins.sh --zip`. Starts as a list of our own GitHub release zips with their hashes; the pedal downloads, checks and installs into `/data/lv2`.

Not planned: the Slint touch UI and Buildroot image (our LCD + knobs + phone app cover the UI; Raspberry Pi OS with the overlay root covers the system), the Pi 5 / mini-PC targets for V1–V2 (V3 is already Pi 5), and their parallel routing (A/B, Mix, L/R splits, send/return blocks anywhere): too much CPU for the Pi 4 for now; our split output (`software/melon-pedald/melon_pedald/split.py`) covers the main case.

### Ideas from Ardor (added 2026-11-24, decided to do later)
[Ardor](https://github.com/balazsbencs/ardor) (MIT; its FFTW part is GPL) is another Raspberry Pi 4 guitar processor: one C++20 program with built-in effects, LVGL touchscreen, Go/React web manager, Buildroot image. Compared with our plugin-host design (JACK + mod-host + LV2 + Python controller) on 2026-11-24. Decision: keep our architecture and **adopt these five features later**.

1. **Done** (melon-mix crossfade, 20 ms, when both chains fit the DSP limit). **Seamless preset changes.** Ardor builds the new engine off the audio thread and swaps it in with a short crossfade. For us: build the new chain beside the old one in spare mod-host instances, then switch the JACK links with a ~10 ms fade, then remove the old blocks. Today a preset with different plugins rebuilds the chain and leaves a short gap (same plugins = values only, already gap-free).
2. **Done** (buffer per interface in the app: Audio › Buffer; measure with the timing stats). **Lower latency.** Ardor runs 64-frame blocks with full NAM on a Pi 4 (their bench: 64 passes, 32 fails). We run 256 × 3. Measure 128 (and 64) with the bench, per interface (`audio.d/<card>.conf`); see `dsp-budget.md` §7.
3. **Done** (DSP card in the app: worst, close calls, late, longest xrun, period; Reset). **Callback timing stats.** Ardor counts over-budget callbacks, gaps and the worst callback time. Add the same to the DSP meter (LCD header, app): worst period time and late callbacks, next to the xrun count.
4. **Done** (app: scene bar; pedal: footswitch 2, MIDI PC in scene mode; trails 8 s). **Scenes.** Four named parameter snapshots inside a preset (values, block on/off, a level trim), recalled from the footswitches without rebuilding the chain, switched instantly or over 0.1–10 s. Delay/reverb can "let ring" when bypassed.
5. **Done, without Buildroot** (`setup-readonly.sh`: Raspberry Pi OS overlay root + `/data`). **Buildroot / read-only root.** A reproducible firmware image with a read-only root and a writable data partition, so pulling the plug can't corrupt the system (our software architecture already plans a read-only root + `/data`).

Not planned: Ardor's compiled-in effects and cloud service (we keep LV2 plugins and the Bluetooth app).

### Ideas from the TONE3000 DIY pedal (added 2026-11-24, decided to do later)
[t3k-diy-pedal](https://github.com/tone-3000/t3k-diy-pedal) (MIT) runs NAM A2-Lite captures on an Electrosmith Daisy Seed (no Linux, four presets of one or two blocks, web app over USB). Its firmware doesn't apply to the Pi, but its gain staging and TONE3000 integration do. Decision: **adopt these seven later**, and **keep both NAM sizes (Full and Light)**: they ship A2-Lite only; we keep Melon NAM's Model Size choice.

1. **Done** (Melon NAM Input Calibration + Interface Level; `INPUT_DBU` in audio.d). **NAM input calibration.** Captures with calibration data store `input_level_dbu` (dBu at the gear for 0 dBFS). Feed each capture `pedal_input_dbu − input_level_dbu` dB, so it reacts like the real gear. Melon NAM gets an input-calibration parameter; the pedal sets it from a per-interface figure (`INPUT_DBU` in `audio.d/<card>.conf`; their pedal is +2.2 dBu). Captures without the data stay at unity; the input knob still trims on top.
2. **Done** (Melon NAM Calibrated Out; the pedal switches it on for a NAM feeding a NAM). **Calibrated hand-off between two captures.** When a capture feeds another one (drive capture into amp capture) and carries `output_level_dbu`, scale its output by `output_level_dbu − pedal_input_dbu` dB instead of normalizing, so the second capture is pushed as hard as the real pedal pushed the real amp. Needs the controller to know which NAM block feeds which.
3. **Done**. **Loudness normalization with a ±12 dB clamp.** The last capture is brought to −18 dB loudness, never adjusted by more than ±12 dB (unity without data). Melon NAM already normalizes (NeuralAudio's recommended level); add the clamp.
4. **Done** (Melon Cab, `cab::unityGain`). **Cab IR at unity in-band gain.** Scale the IR so its mean power response over 100 Hz–5 kHz (log-spaced) is 0 dB, so amp-only and amp + cab presets sit at the same level. Melon Cab uses JUCE's energy normalization today. Folded into the IR at load.
5. **Done** (melon-mix peaks: LED flash, CLIP IN / OUT in the LCD header, app). **Clip indicator.** Flag input or output peaks ≥ 0.98 of full scale: LED flash, LCD header and app.
6. **Done** (app: T3K screen; the pedal downloads the files itself). **TONE3000 in the app.** TONE3000 sign-in (OAuth PKCE), browse tones, download `.nam` / IR files straight into the pedal's library (`/data/media/NAM`, `/data/media/IR`). Store each file's TONE3000 model id in the preset so a missing file can be fetched again. Needs a TONE3000 API key.
7. **Done** (plugins zip: already in melon_plugins' build.yml; APK: android.yml). **Release builds on GitHub Actions.** Build the arm64 Melon Plugins release zip on every tag (the Pi installs it with `install-melon-plugins.sh --zip`, no compiling on the Pi) and an APK for the Android app.

Confirmed by their design: NAM Light (A2-Lite, ≈ 9 % CPU on our Pi 4) is good enough to ship as a product; our 9 V op-amp rail avoids the input clipping their single 5 V TL072 buffer has (≈ −1 dBu).
