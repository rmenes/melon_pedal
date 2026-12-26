# Melon Arcade

NES, SNES and Genesis games and Doom on the Melon Pedal, in the Melon design, played with the game controller
(8BitDo Ultimate C dongle, see `docs/gamepad.md`). A launcher in the spirit of MinUI, built for the pedal.

## Install / remove (on the Pi)

    cd software/melon-arcade
    sudo ./install.sh                         # emulators + /opt/melon-arcade + ROM folders
    sudo ../system/setup-usb-import.sh        # once, so USB sticks can bring ROMs (put_ROMs_here)

    sudo /opt/melon-arcade/uninstall.sh       # remove; keeps games and saves
    sudo /opt/melon-arcade/uninstall.sh --purge   # remove everything, games and saves too

Separate from the pedal on purpose: its own folder and process. melon-pedald only shows **Melon Arcade** in the
Games tab while `/opt/melon-arcade` exists, starts it, and stops it. Removing it changes nothing else.

## Playing

- Pedal: hold knob 4 (browser) → press knob 2 to the **Games** tab → **Melon Arcade** → press knob 4.
- Launcher: D-pad ↑↓ = game · ←→ or LB/RB = **Recent · NES · SNES · Genesis · Doom** · **A** = play (picks up where you
  left: RESUME) · **X** = start over · **B** = quit the arcade. Knob 1 press also quits.
- In a game: the controller plays (by position, Nintendo style: bottom = B, right = A, left = Y, top = X; LB/RB =
  L/R; the left stick also steers). **Home** (or Select + Start) = menu: Resume · Save state · Load state ·
  Reset game · Volume · Quit to games.
- Leaving a game (menu, knob 1, the tuner, a preset change from the app or MIDI) saves where you were; the
  cartridge save (SRAM) is kept too. Footswitch: tap = bypass as always; hold = tuner (leaves the arcade).
- The guitar keeps playing: game sound is mixed in at the outputs (volume in the in-game menu). Doom mutes it.
- Without a controller the knobs work the launcher and the menu: turn 1 = up / down, turn 2 = left / right,
  press 4 = A, press 2 = B, press 3 = the in-game menu.

## Doom: Meloom

**Meloom** is [Freedoom](https://freedoom.github.io) (a free game for the Doom engine) with Melon pictures: title,
logo, menus and status bar with a melon hero's face, melon slices as health, watermelons as exploding barrels, a
flying melon that spits seeds, melon crates and company signs. *Meloom* is Freedoom phase 1, *Meloom 2* phase 2.
Levels, the other monsters, weapons, sounds and music are Freedoom's. Your own Doom `.wad` files work too (folder `Doom`).

| | Controller (Xbox names) | Pedal |
|---|---|---|
| walk, step sideways | left stick; D-pad ↑ ↓ | knob 2; knob 3 |
| look | right stick; D-pad ← → | knob 1 |
| fire | RT or X | footswitch (hold = keep firing) |
| open doors, OK in menus | A | press knob 4 (or footswitch 2) |
| weapon | LB / RB | knob 4 |
| run | LT or B (B = back in menus) | |
| map | Y or Select | |
| Doom's menu | Start | press knob 2 |
| Melon Arcade menu | Home (or Select + Start) | press knob 3 |
| back to the pedal, game saved | | press knob 1 |

- While Doom runs **the guitar is muted** and the footswitch belongs to the game (no bypass, no tuner). Both come
  back when you leave it, also when the game crashes.
- `install.sh` ends with `doom/install-doom.sh`: it builds the PrBoom core from source (Debian has no package; fixed
  version plus `doom/prboom-melon.patch`), downloads Freedoom 0.13.0 (checksum checked) and lets `doom/build.py` paint
  the melons into copies of it. To change a picture: `doom/art.py`, then run `install-doom.sh` again.
- Freedoom: BSD licence, © 2001-2024 its contributors; PrBoom: GPL. Licences and names are installed in
  `/opt/melon-arcade/doom/` and shown on the game's credits pages.

## Games (ROMs)

Only games you own, or homebrew. Like the NAM / IR folders:

- **USB stick:** folder `put_ROMs_here/` with `NES/`, `SNES/`, `Genesis/`, `Doom/` inside (sub-folders are fine). Plug it in;
  the files are copied to `/data/media/ROMs` and you can pull the stick out.
- **Network share:** `\\melon-pedal\Melon\ROMs\NES` (etc.).
- Files: NES `.nes .fds .unf`, SNES `.sfc .smc .fig .swc .bs`, Genesis `.md .gen .smd .bin` (+ Master System
  `.sms`, Game Gear `.gg`, same core), Doom `.wad`, `.zip` with one game. New games appear in the launcher within seconds.
- Names are tidied: `Super Mario World (USA) [!].sfc` → *Super Mario World*.

## How it works

| Part | File |
|---|---|
| libretro front-end (ctypes): loads the Debian cores Nestopia, Snes9x, Genesis Plus GX, and PrBoom | `melon_arcade/libretro.py` |
| Picture → shared memory `/dev/shm/melon-arcade.fb` (320×240 RGB565); melon-display shows it (op `external`) | `melon_arcade/frame.py`, `melon-display/melon_display/external.py` |
| Sound → JACK client `melon-arcade`, mixed at the pedal's outputs, resampled to JACK's rate; the emulator follows the sound clock | `melon_arcade/audio.py` |
| Controller (read straight from `/dev/input`; melon-pedald ignores it meanwhile) | `melon_arcade/pad.py` |
| The pedal's knobs and footswitch as a controller, and the socket to melon-pedald (knobs in, "mute the guitar" out) | `melon_arcade/controls.py` |
| Meloom: WAD files, pictures, builder, installer | `doom/` |
| Launcher, loading, in-game menu (fonts, themes and slices from melon-display) | `melon_arcade/screens.py` |
| ROM library, saves (`/data/arcade`: saves, states, recent, settings) | `melon_arcade/library.py` |
| Pedal side: start / stop, Games tab entry | `melon-pedald/melon_pedald/arcade.py` |

- Runs on the UI cores (0–1), never the audio cores (2–3). All three systems fit the LCD 1:1 (NES 256×240,
  SNES 256×224, Genesis 320×224); Doom's 320×200 is stretched to the full 240 lines, its real 4:3 shape; SNES hi-res modes are halved. The SPI LCD shows ~30 fps; games run at full speed.
- Tests (no real cores needed: a tiny fake core is built from `tests/fakecore.c`):
  `python3 -m unittest discover -s tests` here, and `tests/test_arcade_link.py` in melon-pedald.
