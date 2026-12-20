# Melon Player

An LV2 block for the Melon Pedal's chain: plays one of the recorder's takes (a WAV file in the Recordings
folder) **once** or **in a loop**, on top of the guitar. Plain C, no JUCE, built on the Pi in a second.

| Knob | |
|---|---|
| **Play** | On = play from the top, Off = stop (faded). A one-shot that reaches its end turns it Off again. |
| **Mode** | Once / Loop (can change while it plays) |
| **Take** | a take of the Recordings folder, chosen like a NAM model (LCD file browser, app) |
| **Level** | −40…+6 dB |

- The guitar goes through at unity, always. Melon Player goes **last** in the chain, so the take (already recorded
  "as heard") isn't run through the effects again; move it anywhere like any block.
- The take is read into memory by the LV2 worker (5 minutes at most), resampled to the JACK rate, its ends faded a
  few ms so the loop point never clicks. Any WAV: 8/16/24/32-bit, float, mono or stereo, any rate.
- Footswitch 1 or 2 set to *Player* (app → Setup › Footswitches), the MIDI map's Player actions and the app's ▶
  buttons all play / stop this block. Presets and the last-sound state never save Play on: loading a preset never
  starts a take, and a take that plays keeps playing when the next preset has the same chain.
- The plugin reports `playing` (control output port); melon-pedald asks mod-host for it (`monitor_output`).

## Build and install

`software/system/install.sh` builds and installs it (needs `sudo apt install gcc make lv2-dev`). By hand:

```
make && make install                   # into ~/.lv2/melon-player.lv2
sudo systemctl restart melon-modhost   # mod-host reads the installed plugins only at start
```

Test without a Pi: `make test` (a small LV2 host: pass-through, one-shot end, loop, fade, level, resampling).
