# Melon Pedal — Plugin presets (per block)

**2026-12-03.** Every block of the chain now has its own presets, like the preset row of Melon Plugins on the computer. They sit next to the 24 **chain presets** (whole sound, `presets.py`), which are unchanged.

## What a plugin preset is

| | Factory | User |
|---|---|---|
| Where | Built in: `melon_pedald/factory_presets.json`, made from melon_plugins' `FactoryPresets.h` | `.melonpreset` files in `~/Documents/Melon Plugins/Presets/<Plugin name>/` (or `$MELON_PRESETS_DIR`) |
| List | "Default" + the plugin's 10 factory presets | Up to 64 per plugin, sorted by name |
| Edit | Read-only | Save, overwrite, delete |

- **Same file format and folder layout as the desktop plugins** (`shared/MelonPresets.h`): `<MelonPreset plugin="…" name="…" version="1"><PARAM id="mode" value="3"/>…</MelonPreset>`. A preset saved on the computer can be copied to the pedal and back.
- Values in real units by parameter id; **Bypass is never stored**; parameters a preset doesn't list go to their default; out-of-range values are clamped.
- **Melon NAM / Melon Cab:** the file is the `model` / `ir` attribute (absolute path, as on the computer). On the pedal it is matched to the library by its path inside the library folder, else by file name. Factory presets and presets without the attribute keep the current file.
- Loading a preset goes through the DSP budget check (e.g. a NAM preset at Model Size Full).
- A chain preset remembers each block's plugin preset **name** (`"preset"` in its chain entry), so the LCD and app can show it after loading.
- **`*` = edited**: the block's values differ from the preset since it was loaded or saved.

## Factory presets: `software/tools/factory_presets/extract.py`

Compiles each plugin's `FactoryPresets.h` with g++ against a small JUCE-free stub (`stub/MelonPresets.h`) and writes `factory_presets.json`, so the pedal has exactly the presets of the computer. **Re-run after changing or adding factory presets** in melon_plugins:

```
python3 software/tools/factory_presets/extract.py ~/melon_plugins
```

2026-12-03: 21 plugins × 10 presets.

2026-12-22: also the presets of the mda synths (JX10 52, DX10 32, Piano 8, ePiano 4), read from the `mda-lv2` package on the computer that runs the script.

## On the pedal (LCD, NexFoot)

- **Hold D** (browser) → **press B** → new tab **"<Plugin> presets"** (tabs: presets → plugin presets → plugins → audio).
- Turn A = move. Rows: **+ Save as new preset**, then Default and factory presets (F), then user presets (01, 02…). ▶ marks the block's preset.
- **Press D** = load (on the first row: open the name editor, then press D = save).
- **Press C** on a user preset = overwrite it with the block's current sound.
- The play screen's sub-line shows the block's preset: `Monolithic Synthesis · Saw Lead *`.

## In the app (Sound tab)

Above the knob pages: **◀ [ Preset name * ] ▶ · Save · Save as…**, like on the computer.
- ◀ ▶ step through the list; tap the name for the full list (Factory / My presets), with ✕ to delete a user preset (asks first).
- **Save** overwrites the current user preset; on a factory preset it opens Save as.
- Shown only when the pedal reports the `plugin_presets` feature.

## Remote API (remote.py)

- app → pedal: `pp_load {gen, i}`, `pp_save {gen, name}`, `pp_delete {gen, i}`, `get {what: "pp"}`
- pedal → app: `pp {gen, plugin, list:[{name, f}], cur, name, edited}` after hello, on change, and when the `*` changes.

## Files

- `melon_pedald/plugin_presets.py` (new), `factory_presets.json` (generated)
- `__main__.py` (Pedal: `pp_entries`, `pp_state`, `load_plugin_preset`, `save_plugin_preset`, `delete_plugin_preset`; browser tab, save screen), `chain.py` (`Block.preset`), `presets.py`, `display.py`, `remote.py`
- App: `Protocol.kt`, `PedalViewModel.kt`, `PedalScreen.kt`
- Tests: `tests/test_plugin_presets.py` (7 tests) — all 37 pedald tests pass.

## Later

Both are in the [backlog](optimization-backlog.md#plugin-presets-follow-ups-added-2026-12-08).


- Import `.melonpreset` files from the USB stick (a `put_PRESETS_here` folder, like NAM / IR).
- MIDI Program Change → plugin preset of the selected block (optional).
