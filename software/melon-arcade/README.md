# Melon Arcade

NES, SNES and Genesis games on the Melon Pedal, in the Melon design, played with the game controller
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
- Launcher: D-pad ↑↓ = game · ←→ or LB/RB = **Recent · NES · SNES · Genesis** · **A** = play (picks up where you
  left: RESUME) · **X** = start over · **B** = quit the arcade. Knob 1 press also quits.
- In a game: the controller plays (by position, Nintendo style: bottom = B, right = A, left = Y, top = X; LB/RB =
  L/R; the left stick also steers). **Home** (or Select + Start) = menu: Resume · Save state · Load state ·
  Reset game · Volume · Quit to games.
- Leaving a game (menu, knob 1, the tuner, a preset change from the app or MIDI) saves where you were; the
  cartridge save (SRAM) is kept too. Footswitch: tap = bypass as always; hold = tuner (leaves the arcade).
- The guitar keeps playing: game sound is mixed in at the outputs (volume in the in-game menu).

## Games (ROMs)

Only games you own, or homebrew. Like the NAM / IR folders:

- **USB stick:** folder `put_ROMs_here/` with `NES/`, `SNES/`, `Genesis/` inside (sub-folders are fine). Plug it in;
  the files are copied to `/data/media/ROMs` and you can pull the stick out.
- **Network share:** `\\melon-pedal\Melon\ROMs\NES` (etc.).
- Files: NES `.nes .fds .unf`, SNES `.sfc .smc .fig .swc .bs`, Genesis `.md .gen .smd .bin` (+ Master System
  `.sms`, Game Gear `.gg`, same core), `.zip` with one game. New games appear in the launcher within seconds.
- Names are tidied: `Super Mario World (USA) [!].sfc` → *Super Mario World*.

## How it works

| Part | File |
|---|---|
| libretro front-end (ctypes): loads the Debian cores Nestopia, Snes9x, Genesis Plus GX | `melon_arcade/libretro.py` |
| Picture → shared memory `/dev/shm/melon-arcade.fb` (320×240 RGB565); melon-display shows it (op `external`) | `melon_arcade/frame.py`, `melon-display/melon_display/external.py` |
| Sound → JACK client `melon-arcade`, mixed at the pedal's outputs, resampled to JACK's rate; the emulator follows the sound clock | `melon_arcade/audio.py` |
| Controller (read straight from `/dev/input`; melon-pedald ignores it meanwhile) | `melon_arcade/pad.py` |
| Launcher, loading, in-game menu (fonts, themes and slices from melon-display) | `melon_arcade/screens.py` |
| ROM library, saves (`/data/arcade`: saves, states, recent, settings) | `melon_arcade/library.py` |
| Pedal side: start / stop, Games tab entry | `melon-pedald/melon_pedald/arcade.py` |

- Runs on the UI cores (0–1), never the audio cores (2–3). All three systems fit the LCD 1:1 (NES 256×240,
  SNES 256×224, Genesis 320×224); SNES hi-res modes are halved. The SPI LCD shows ~30 fps; games run at full speed.
- Tests (no real cores needed: a tiny fake core is built from `tests/fakecore.c`):
  `python3 -m unittest discover -s tests` here, and `tests/test_arcade_link.py` in melon-pedald.
