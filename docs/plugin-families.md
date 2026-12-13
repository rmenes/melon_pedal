# Melon Pedal — Plugin families (2026-12-13)

Besides Melon Plugins, the pedal runs third-party LV2 plugins (bundles in `other_lv2/`, prebuilt for arm64).
To keep them easy to find, every plugin belongs to a **family** (who made it), and the pedal and the app
show the plugins family by family. The family is separate from the **chain category** (gate, drive, mod, ...),
which still decides where "Add block" puts a plugin.

## Families

| Family | Plugins (in `other_lv2/`) | URI prefix |
|---|---|---|
| **Melon** | Melon Plugins (`~/.lv2`, from `install-melon-plugins.sh`) | `https://github.com/melon-audio/` |
| **Guitarix** | 40: drives/fuzzes (Tube Screamer, Muff, Fuzz Face, Range Master, MXR, ...), wahs, delays, echoes, chorus, flanger, phaser, trem, vibe, reverbs, multiband comp/dist/delay/echo/reverb, OC-2, Detune, Expander, Slow Gear, Tape | `http://guitarix.sourceforge.net/` |
| **TAP** | Chorus/Flanger, Fractal Doubler, Stereo Echo, Vibrato | `http://moddevices.com/plugins/tap/` |
| **Poly** | Poly Effects (Beebo): Chorus, Flanger, Harmonic Trem (+ Ext versions), Vibrato, Bitcrushed Delay | `http://polyeffects.com/` |
| **Infamous** | Cheap Dist, Bent Delay | `http://ssj71.github.io/infamousPlugins` |
| **Other** | anything else (YK Chorus) | — |

Not offered: plugins without an audio input and output (the x42 *Test Signal Generator* in `other_lv2/`), and
*GxTuner* (the pedal has its own tuner).

**Guitarix from Debian:** the Pi also has the `guitarix-lv2` package (`/usr/lib/lv2`), a superset of the Guitarix
bundles in `other_lv2/` (the copies in `~/.lv2` win). Its 35 extra plugins are named and placed too (2026-12-13):
amps (Gx Amplifier, JCM800 Pre, Metal Amp/Head, Redeye Chump/Big Chump/Vibro Chump), Gx Cabinet, drives (Rat,
Boss DS-1, Big Muff Pi, Tonebender, Hornet, Booster, Hog's Foot, Mole), Compressor, Sustainer, Wah Wah, Switched
Tremolo, Echo Cat, Room Simulator, Shimmer Reverb, Zita Reverb, Graphic/Bark EQ, HF Brightener, Live Looper.
On the Pi that makes Melon 20 · Guitarix 74 · TAP 4 · Poly 8 · Infamous 2 · Other 1.

## Where it shows

- **LCD plugins tab** (browser, press B from presets): one family at a time. Title `Guitarix · 2/6`,
  rows numbered inside the family, the chain category on the right (DRIVE, MOD, DLY, ...).
  **Turn knob 2 (B) = family**, turn knob 1 (A) = move inside it, press C = add block, press D = replace.
- **Phone app**: chips *All · Melon · Guitarix · TAP · Poly · ...* over the Plugins tab and the Add block list.
  "All" shows a header per family. Each row says the family and the category, e.g. `Guitarix · DRIVE`.
- **Remote API**: the `plugins` message has `fam` / `fam_label` per plugin and a `families` list; the list is sorted
  by family, then name (`melon-pedald/melon_pedald/remote.py`).

## Code

- `melon_pedald/families.py`: `FAMILIES` (id, label, URI prefixes; order = order on the pedal) and `THIRD_PARTY`
  (URI → clean display name + chain category, e.g. `GxTubeScreamer` → *Gx Tube Screamer*, drive).
- `chain.category()` checks `THIRD_PARTY` first, then the Melon slug table. New category **filter** (tag **WAH**,
  after Pitch, before Dynamics) for Gx Wah, Auto Wah and GCB-95.
- `melon-pedald` now offers **all** installed plugins (`--match` default is empty; it was `melon`).
- Tests: `tests/test_families.py`.

**Adding a plugin from a new maker:** a line in `FAMILIES` (else it lands in *Other*) and a line per plugin in
`THIRD_PARTY` for its name and category. Without one, the name is tidied (`Gxroom_simulator` → *Gx Room Simulator*)
and the category comes from the plugin's LV2 class (`lv2:DelayPlugin` → delay, ...), else it goes before Delay.

## Install on the Pi

1. Copy `other_lv2/` and `software/plugins/install-other-plugins.sh` to the Pi, e.g. from Windows:
   `scp -r E:\ai-projects\melon_pedal\other_lv2 E:\ai-projects\melon_pedal\software\plugins\install-other-plugins.sh rmenes@melon-pedal.local:~/`
2. On the Pi: `chmod +x ~/install-other-plugins.sh && ~/install-other-plugins.sh ~/other_lv2`
   (installs `libzita-resampler1` and `libfftw3-single3`, which some Guitarix plugins need, and copies the bundles to `~/.lv2`).
3. Copy the updated controller (`software/melon-pedald/melon_pedald/`) to `/home/rmenes/melon-pedald/`.
4. `sudo systemctl restart melon-modhost` (mod-host only reads plugins at start; the controller restarts with it).

## Open points

- **DSP cost:** none of these plugins is benched yet, so each counts as 10 % (`chain.DEFAULT_COST`) and the chain
  limit fills fast. Bench them with `tools/dsp_bench.py` to get real numbers into `plugin_costs.json`.
- Plugins with many controls (Gx Multiband Comp: 34) get many knob pages; pedal profiles could trim them later.
- Gx Auto Wah has no controls on the pedal (its .ttl exposes none).
- Licences: Guitarix, TAP, Infamous: GPL; Poly Effects: ISC; YK Chorus: GPL. Fine for the private repo; check before
  shipping the bundles with a public release.
