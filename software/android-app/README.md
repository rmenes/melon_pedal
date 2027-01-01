# Melon Pedal — Android app

Edits the pedal over Bluetooth LE through `software/melon-ble`. Kotlin + Jetpack Compose, Android 8.0+ (API 26).

**Screens**
- **Chain strip** (under the preset band, multi-FX pedals): one chip per block like the LCD — lit = on, dim = off,
  cream frame = the block on the knobs — and the DSP load. Tap a chip to put that block on the knobs.
- **Chain:** DSP meter (predicted / live / peak / xruns against the 85 % limit), the blocks in signal order with an
  on/off switch, ▲ ▼ to move and ✕ to remove; tap a block to edit it on the Sound tab. **+ Add block** lists the
  plugins by category with their DSP cost ("won't fit" / "Light only" for Melon NAM); the pedal puts the new block at
  its category's place. Older pedals without the chain API simply don't show the strip and the tab.
- **Connect:** finds pedals nearby (filters on the Melon service UUID), remembers the last one, reconnect button.
- **Sound:** every parameter of the selected block's plugin, grouped in pages of four like the pedal. The page that is
  on the physical knobs is outlined and shows knob numbers 1–4; "put on knobs" moves the pedal to another page.
  Sliders (log scale where the plugin says so), switches for toggles, chips or a menu for lists.
  **Tap the value** to type an exact number ("," or "." as decimal mark, ± button for negative values).
  Double-tap a parameter's name to reset it to the default. GraphicEQ-style plugins also get a band graph.
  The button at the top bypasses only this block (same as its switch in Chain); it stays in place while the knobs scroll.
- **Presets:** 4 banks × 6 slots, tap to load, *Save current sound…* (name up to 16 characters, pick the slot).
- **Plugins:** tap to put another plugin into the selected block.
- Big **BYPASS / EFFECT ON** button, preset band with **EDITED** chip, same colours as the LCD.

- **Audio** (top bar): input / output of the interface, and **Split**: on/off for the split output (Left = chain,
  Right = chain + Melon Cab), the cab's IR (from the pedal's IR library) and its controls. Not part of presets.
- **Setup → Input & output levels:** live IN / OUT meters (input target −12…−6 dBFS), **Check levels** (play hard
  10 s → input gain advice, output clipping, this sound vs the dry guitar with "Set preset level to …"), the preset
  level slider, and the LCD meter switch.
- **Setup → MIDI controllers:** the MIDI inputs the pedal reads (USB / Bluetooth); **Bluetooth controllers**: Scan,
  tap a found controller to add it (the pedal connects and remembers it, and reconnects it by itself), Forget;
  **What the buttons do**: the pedal's MIDI map — rules like "CC 20 · press → Next preset" or "Program Change 5 →
  Scene B" (a Program Change without a rule follows the Program Change setting); tap a rule to edit (message, number, press/release/every message, channel, action,
  preset, controller), ✕ to delete, **+ Add rule**, Reset. While a rule is open, a button pressed on the controller
  fills in the message and does nothing on the pedal. Besides presets, scenes and bypass a rule can switch a block,
  move a plugin parameter (expression pedal, with a from-to range), switch a parameter between two values, turn a
  pedal knob, or start the tuner, a recording or the player. The pedal's own browser (MIDI map) edits the same rules.
- **Setup → Web interface:** the address of the pedal's editor for a browser (tap to copy) and its password. Over
  Bluetooth the pedal doesn't ask for the current password, so a forgotten one is replaced here.
- **Wi-Fi** (top bar) is also reachable while the app is still "Reading the pedal…".
- Connecting: the app repeats its hello until the pedal answers, and also turns on Chain / DSP / Audio when the
  pedal's state shows them, so a hello lost right after connecting can't hide those features any more.

Knob turns, MIDI and footswitch changes on the pedal show up in the app live; app changes show up on the LCD.

## Build

1. Install Android Studio (Ladybug or newer).
2. *File → Open* → this `android-app` folder. Let it sync; if it offers to update the Android Gradle
   Plugin, Kotlin or the Compose BOM, accept. (The Gradle wrapper jar isn't checked in; Android Studio
   uses `gradle/wrapper/gradle-wrapper.properties`. To build from a terminal, run `gradle wrapper` once.)
3. Enable *Developer options → USB debugging* on the phone, plug it in, press **Run**.

## Code map

| File | What it does |
|---|---|
| `ble/PedalBle.kt` | Scan, connect, MTU 517, subscribe to TX, line reassembly, one-at-a-time GATT write queue |
| `data/Protocol.kt` | JSON messages of the remote API, parameter formatting (same text as the LCD) |
| `PedalViewModel.kt` | State, sends slider moves at most ~30×/s (newest value only), ignores echoes while dragging |
| `ui/PedalScreen.kt`, `ui/Controls.kt`, `MainActivity.kt` | Compose screens |
| `ui/LevelsScreen.kt` | Levels: IN / OUT meters, level check, preset level, LCD meter |
| `ui/MidiScreen.kt` | MIDI controllers: inputs, Bluetooth scan / add / forget, the MIDI map editor, last message |
| `ui/Theme.kt` | Melon colour tokens from `docs/lcd-gui-design.md`, one palette per melon: the app follows the pedal's screen theme (Setup → Screen theme), same colours as `melon-display/themes.py`, and opens in the last one seen |
| `ui/PluginFamilies.kt` | Family chips (Melon, Guitarix, TAP, Poly, ...) over the plugin lists, see `docs/plugin-families.md` |

Fonts: the app uses the system font. To match the LCD, add Fredoka / Barlow Semi Condensed TTFs to
`app/src/main/res/font/` and set them in `Theme.kt`.

## 0.6 (2026-12): scenes, timing, buffer, MIDI, TONE3000

- **Scenes:** the bar under the bypass button: tap A-D to recall, long-press to save / rename / clear;
  *Ramp · Level* sets the change ramp and the scene's level trim. Saving a scene also saves it into the chain
  preset the sound came from.
- **Chain tab › DSP:** timing stats (worst, close calls, late callbacks, period) with Reset, and clip counts.
  A red **CLIP IN / CLIP OUT** badge appears next to the preset name when the pedal clips.
- **Audio › Buffer:** the JACK buffer for this interface (the pedal restarts its audio).
- **Setup › MIDI Program Change** (Presets / Plugin / Scenes / Off) and **Trails**.
- **T3K (TONE3000):** sign in, pick a tone (favorites, downloads, trending, or TONE3000's catalog), send a model to
  the pedal. The pedal downloads it over its own Wi-Fi. A preset whose TONE3000 file is missing shows a banner
  with *Fetch from TONE3000*.

### TONE3000 key

The publishable key is not in the repository. Put it in `software/android-app/local.properties`:

    TONE3000_CLIENT_ID=your_publishable_key

(or a Gradle property / environment variable of the same name; on GitHub: the repository secret
`TONE3000_CLIENT_ID`). Register `melonpedal://tone3000` as the redirect URI for the key on TONE3000. TONE3000's
design requirements ask for their official logo assets in the sign-in splash and tone lists: the app shows the
name as text for now; add the assets from TONE3000 before publishing the app.
