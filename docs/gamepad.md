# Melon Pedal — Game controller (2026-12-13)

An X-input game controller drives the pedal, its menus and its games. Tested model: **8BitDo Ultimate C 2.4 GHz**
with its USB dongle (dongle in X-input mode). The Pi sees it as an Xbox 360 pad (kernel driver `xpad`, part of
Raspberry Pi OS): nothing to install.

- `melon-pedald/melon_pedald/gamepad.py` reads `/dev/input/event*` directly (no Python package), finds the pad in
  `/proc/bus/input/devices` once a second, so it can be plugged in or pulled out at any time.
- The pedald service runs with the `input` group (`SupplementaryGroups=… input` in `melon-pedald.service`).
- LCD header: **PAD** while one is connected. `--no-gamepad` turns it off.
- Fixed mapping for now; a mapping screen in the app (like the MIDI map) can come later.

## Mapping

| Where | Control | Action |
|---|---|---|
| Play screen | D-pad ← / → | previous / next saved preset |
| | D-pad ↑ / ↓ | previous / next block of the chain |
| | A | selected block on / off |
| | B | bypass the whole pedal |
| | X | tuner (A, B, X or Home leaves it; left stick = tuning) |
| | Y, RB / LB | next / previous knob page |
| | left stick ↕ / right stick ↕ | parameter 1 / 2 of the page (up = more) |
| | left stick ↔ / right stick ↔ | parameter 3 / 4 |
| | hold LT / RT | fine / fast while moving a stick |
| | Start | browser |
| | Home | back to the play screen from anywhere |
| Browser | D-pad ↑ / ↓ (held: repeats) | move |
| | D-pad ← / → | plugins tab: previous / next family; other tabs: 6 rows |
| | A | choose (like knob 4) · X = knob 3's action (add block, overwrite) |
| | B / Select | back · LB / RB = previous / next tab |
| MIDI mapping | D-pad ↑ / ↓ · ← / → | line · change it |
| | A · X twice · B | save · delete · cancel |
| Save | D-pad ← / → · ↑ / ↓ · LB / RB | cursor · character · slot; A = save, B = cancel |
| File browser (NAM / IR) | D-pad ↑ / ↓ · A · B | move · open / choose · up a folder / back |
| Games | D-pad or left stick | move / steer (Snake: press the direction you want) |
| | A | start / launch (Tempest: zapper) |
| | B / Start | pause / go on |
| | Select / Home | quit |

**Doom** (Melon Arcade) uses both sticks and the triggers: see `software/melon-arcade/README.md`.

The footswitch still works as always (tap = bypass, hold = tuner), except in Doom, where it fires.

## Tests

`tests/test_gamepad.py`: fake pad events through the real pedal logic (finding the pad, play buttons, presets
on the D-pad, sticks turning parameters with a dead zone, browser, games), and the display side (paddle moves
while held, Snake steers by direction, A doesn't pause).
