# Melon Pedal — Plugin families (2026-12-13, types and new packs 2026-12-22)

Besides Melon Plugins, the pedal runs third-party LV2 plugins (bundles in `other_lv2/`, prebuilt for arm64).
To keep them easy to find, every plugin belongs to a **family** (who made it), and the pedal and the app
show the plugins family by family. Inside a family the plugins are grouped by **type**: the chain category (gate, fuzz, drive, amp, mod, ...), which also
decides where "Add block" puts a plugin.

## Families

| Family | Plugins (in `other_lv2/`, except TooB) | URI prefix |
|---|---|---|
| **Melon** | Melon Plugins (`~/.lv2`, from `install-melon-plugins.sh`) | `https://github.com/melon-audio/` |
| **Guitarix** | 40: drives/fuzzes (Tube Screamer, Muff, Fuzz Face, Range Master, MXR, ...), wahs, delays, echoes, chorus, flanger, phaser, trem, vibe, reverbs, multiband comp/dist/delay/echo/reverb, OC-2, Detune, Expander, Slow Gear, Tape | `http://guitarix.sourceforge.net/` |
| **GxPlugins** | 42 pedal and amp models from [GxPlugins.lv2](https://github.com/brummer10/GxPlugins.lv2): 12 fuzzes (Sun Face, Super Fuzz, Tone Machine, ...), 19 drives (SD-1, Guv'nor, Bottle Rocket, ...), 9 amps (Plexi, Ampeg SVT, Vox MKII, ...), Ultra Cab, Quack auto wah | same as Guitarix; listed in `families.GXPLUGINS` |
| **TooB** | 27 from [ToobAmp](https://github.com/rerdavies/ToobAmp): NAM, ML Amplifier, Power Stage, Tone Stack, Cab IR, Cab Simulator, CE-2 Chorus, BF-2 Flanger, Phaser, Tremolo, Delay, Convolution Reverb, Freeverb, EQs, Noise Gate, Input Stage, Mix, Volume | `http://two-play.com/plugins/` |
| **TAP** | Chorus/Flanger, Fractal Doubler, Stereo Echo, Vibrato | `http://moddevices.com/plugins/tap/` |
| **Poly** | Poly Effects (Beebo): Chorus, Flanger, Harmonic Trem (+ Ext versions), Vibrato, Bitcrushed Delay | `http://polyeffects.com/` |
| **Infamous** | Cheap Dist, Bent Delay | `http://ssj71.github.io/infamousPlugins` |
| **mda** | 4 synths from Debian's `mda-lv2`: JX10, DX10 FM, ePiano, Piano. They play the notes of Monolithic Synthesis: see [midi-synths.md](midi-synths.md) | `http://drobilla.net/plugins/mda/` |
| **Other** | anything else (YK Chorus) | — |

Not offered: plugins without an audio input and output, except synths played over MIDI (the x42 *Test Signal Generator* in `other_lv2/`), and
*GxTuner* (the pedal has its own tuner). Of ToobAmp: the tuner, the spectrum analyzer (it draws in its own window), and
the file player, recorders and loopers, which are made for the PiPedal host (*4Looper* crashes mod-host when it
loads, which would stop all sound). Of the mda pack, everything but the synths (about 30 old effects). GxPlugins' Slow Gear is the plugin Guitarix already has.

**Files for TooB:** *TooB NAM* reads the same `/data/media/NAM` library as Melon NAM, *TooB Cab IR* and *TooB Convolution
Reverb* read `/data/media/IR`, and *TooB ML Amplifier* its own model format in `/data/media/ML`. The files that come
with ToobAmp are copied there as `IR/TooB Cab`, `IR/TooB Reverb` and `ML`. The knob opens the pedal's file browser.

**Guitarix from Debian:** the Pi also has the `guitarix-lv2` package (`/usr/lib/lv2`), a superset of the Guitarix
bundles in `other_lv2/` (the copies in `~/.lv2` win). Its 35 extra plugins are named and placed too (2026-12-13):
amps (Gx Amplifier, JCM800 Pre, Metal Amp/Head, Redeye Chump/Big Chump/Vibro Chump), Gx Cabinet, drives (Rat,
Boss DS-1, Big Muff Pi, Tonebender, Hornet, Booster, Hog's Foot, Mole), Compressor, Sustainer, Wah Wah, Switched
Tremolo, Echo Cat, Room Simulator, Shimmer Reverb, Zita Reverb, Graphic/Bark EQ, HF Brightener, Live Looper.
On the Pi that makes Melon 20 · Guitarix 74 · TAP 4 · Poly 8 · Infamous 2 · Other 1.

## Where it shows

- **LCD plugins tab** (browser, press B from presets): one family at a time. Title `Guitarix · 2/6`,
  rows sorted by type, the type on the right (FUZZ, DRIVE, MOD, DLY, ...) and the place inside it on top (`FUZZ 7/12`).
  **Turn knob 2 (B) = family**, **turn knob 3 (C) = type**, turn knob 1 (A) = move, press C = add block, press D = replace.
- **Phone app and web page**: two rows of chips over the plugin lists, the maker (*All makers · Melon · Guitarix ·
  GxPlugins · TooB · ...*) and the type (*All types · Fuzz · Drive · Amp · ...*), and a heading per group. Pick only a
  type to see it from every maker. In the app each row also says the family and the category, e.g. `Guitarix · DRIVE`.
- **Remote API**: the `plugins` message has `fam` / `fam_label` and `cat` / `type` per plugin, and `families` and `types` lists;
  the plugins are sorted by family, type, then name (`melon-pedald/melon_pedald/remote.py`).

## Code

- `melon_pedald/families.py`: `FAMILIES` (id, label, URI prefixes; order = order on the pedal) and `THIRD_PARTY`
  (URI → clean display name + chain category, e.g. `GxTubeScreamer` → *Gx Tube Screamer*, drive).
- `chain.category()` checks `THIRD_PARTY` first, then the Melon slug table. New category **filter** (tag **WAH**,
  after Pitch, before Dynamics) for Gx Wah, Auto Wah and GCB-95, and **fuzz** (tag **FUZZ**, just before Drive), and
  **synth** (tag **SYNTH**, after Cab).
- `LABELS`: clearer knob names where a plugin repeats them (three "IR" and "Volume" in TooB Cab IR).
- `HIDDEN`: plugins that are never offered.
- File parameters (`rdfs:range atom:Path`, as in ToobAmp) become controls of kind `path` (`catalog.py`); `library.py`
  picks the library from the plugin's `mod:fileTypes`. mod-host gets the file's full path.
- `melon-pedald` now offers **all** installed plugins (`--match` default is empty; it was `melon`).
- Tests: `tests/test_families.py`.

**Adding a plugin from a new maker:** a line in `FAMILIES` (else it lands in *Other*) and a line per plugin in
`THIRD_PARTY` for its name and category. Without one, the name is tidied (`Gxroom_simulator` → *Gx Room Simulator*)
and the category comes from the plugin's LV2 class (`lv2:DelayPlugin` → delay, ...), else it goes before Delay.

## Install on the Pi

1. Copy `other_lv2/` and `software/plugins/install-other-plugins.sh` to the Pi, e.g. from Windows:
   `scp -r E:\ai-projects\melon_pedal\other_lv2 E:\ai-projects\melon_pedal\software\plugins\install-other-plugins.sh rmenes@melon-pedal.local:~/`
2. On the Pi: `chmod +x ~/install-other-plugins.sh && ~/install-other-plugins.sh ~/other_lv2`
   (installs `libzita-resampler1` and `libfftw3-single3`, which some Guitarix plugins need, and the `mda-lv2` synths, copies the bundles to `~/.lv2`,
   and downloads ToobAmp, 14 MB. Without internet on the Pi: `--toob toobamp_1.2.75_arm64.deb ~/other_lv2`).
3. Copy the updated controller (`software/melon-pedald/melon_pedald/`) to `/home/rmenes/melon-pedald/`.
4. `sudo systemctl restart melon-modhost` (mod-host only reads plugins at start; the controller restarts with it).

## Open points

- **DSP cost:** none of these plugins is benched yet, so each counts as 10 % (`chain.DEFAULT_COST`) and the chain
  limit fills fast. The heaviest new ones have a guess in `chain.ESTIMATED_COST` (TooB NAM like Melon NAM: 41 %). Bench them with `tools/dsp_bench.py` to get real numbers into `plugin_costs.json`.
- Plugins with many controls (Gx Multiband Comp: 34) get many knob pages; pedal profiles could trim them later.
- Gx Auto Wah has no controls on the pedal (its .ttl exposes none).
- Licences: Guitarix, TAP, Infamous: GPL; Poly Effects: ISC; YK Chorus: GPL; GxPlugins: GPL
  (source and exact commit: `software/plugins/build-gxplugins.sh`); ToobAmp: MIT and others (not in the repo). Fine for the private repo; check before
  shipping the bundles with a public release.
