# melon-display — the pedal's LCD GUI

Draws the screens from [docs/lcd-gui-design.md](../../docs/lcd-gui-design.md) on the 2.0" ST7789 (320×240 landscape). Hardware v0.5 moves to a 2.8" ILI9341 with the same resolution: the screens stay the same, but `st7789.py` needs an ILI9341 start-up sequence (to do). It runs as its own systemd service. The controller sends it the current state as small JSON messages, and the screen updates within ~50 ms. If the display service stops or crashes, the controller and the audio keep running.

```
controller (knobs, mod-host, presets) ──JSON over UDP 127.0.0.1:5600──► melon-display ──SPI──► ST7789
```

**Working now:** preset and plugin browser (`screen="list"`), save preset (`screen="save"`), Play screen (4 tiles in the knob corners, preset band, EDITED chip, header with bank / page dots / MIDI / CPU, **chain strip** for multi-FX presets: one chip per block, lit = on, dim = off, cream frame = the block on the knobs), bypass state, value pop-up (+ fine adjust), GraphicEQ page (band graph + compact tiles), **9 melon colour themes**, **boot animation**, boot checklist, test pattern.
Previews (rendered by `--png`, with a stand-in font): [play](preview/play.png) · [bypass](preview/bypass.png) · [pop-up](preview/popup.png) · [fine](preview/fine.png) · [enum](preview/popup-enum.png) · [GraphicEQ](preview/eq.png) · [chain](preview/chain.png) · [chain bypassed](preview/chain-bypass.png) · [boot](preview/boot.png) · [test](preview/test.png)

**Later:** menu, settings, tuner, MIDI learn. They're in the design canvas but need controller features first.

## 1. Install on the Pi

From Windows (PowerShell), copy the folder to the Pi (use your Pi user name):

```powershell
scp -r E:\ai-projects\melon_pedal\software\melon-display <user>@melon-pedal.local:~/
```

On the Pi:

```bash
cd ~/melon-display
sudo bash install.sh
```

It installs the Python packages, enables SPI (asks for a reboot the first time), downloads the Fredoka and Barlow Semi Condensed fonts, and starts the `melon-display` service. The screen plays the **melon boot animation** until the controller sends its first state (the start-up checklist shows instead if a step fails, or with `--no-boot-animation`).

Run `sudo bash install.sh` again after copying a newer version.

Useful commands:

```bash
systemctl status melon-display         # is it running?
journalctl -u melon-display -f         # its log (bad messages are reported here)
sudo systemctl restart melon-display
```

## 2. Check the picture

Stop the service and show the test pattern:

```bash
sudo systemctl stop melon-display
cd /opt/melon-display && python3 -m melon_display --test
```

- The green arrow should point to the **back edge** (jacks). If it points to the front, use `--rotation 270`.
- Red / green / blue bars must look right. Red and blue swapped → add `--bgr`. Colours look like a photo negative → add `--no-invert`.
- Noise or stripes → lower the SPI speed, e.g. `--spi-hz 24000000`.

Try options on the command line, then put the ones that work into `/etc/default/melon-display` and run `sudo systemctl start melon-display`.

`python3 -m melon_display --demo` moves fake knobs (no controller needed). `python3 -m melon_display --png out/` renders sample screens to PNG files on any computer, without the LCD.

> Only one program can drive the LCD. If your controller or an old test script also writes to the display, stop that part first.

## 3. Connect the controller

Copy `melon_display/client.py` next to the controller (standard library only), or add `/opt/melon-display` to `sys.path`.

```python
from client import Display          # or: from melon_display.client import Display
lcd = Display()

# when a preset or plugin is loaded, or the page changes: send the whole state
lcd.update(
    bank="BANK 1",
    preset={"number": "01", "name": "Clean Sparkle", "edited": False},
    plugin="Melon GraphicEQ",
    page=1, pages=8,
    params=[   # the 4 parameters on the knobs, in knob order (K1, K2, K3, K4); None = empty tile
        {"label": "125 Hz", "value": 4.5, "min": -12, "max": 12, "unit": "dB", "default": 0},
        {"label": "160 Hz", "value": 3.0, "min": -12, "max": 12, "unit": "dB", "default": 0},
        {"label": "200 Hz", "value": -1.5, "min": -12, "max": 12, "unit": "dB", "default": 0},
        {"label": "250 Hz", "value": -3.0, "min": -12, "max": 12, "unit": "dB", "default": 0},
    ],
)

# every time a knob (or MIDI CC / web slider) changes a value
lcd.param(0, 4.6)                   # tile 0 = knob 1; also shows the value pop-up for 1 s

lcd.bypass(True)                    # footswitch
lcd.fine(True)                      # knob 3 held: fine-adjust pop-up
lcd.update(cpu=23, midi=True)       # header extras (optional)
```

Messages are fire-and-forget: `Display` never blocks and never raises, even if the service isn't running.

### Parameter fields

| Field | Meaning |
|---|---|
| `label`, `value`, `min`, `max` | required |
| `unit` | `dB`, `Hz` (shown as kHz above 1000), `%`, `ms`… |
| `default` | shows the default tick in the pop-up |
| `kind` | `float` (default), `int`, `enum` (needs `options`), `toggle` |
| `options` | enum labels, e.g. `["Sym", "Asym", "Fuzz"]`; `value` is the index |
| `log` | `true` for frequency-type parameters (arc and bar move logarithmically) |
| `decimals` | override the automatic number of decimals |
| `text` | preformatted value (send it with `param(i, v, text="…")`) |
| `band` | GraphicEQ only: band index, so the graph follows the knob |

These fields come straight from the plugin's LV2 metadata (name, minimum, maximum, default, units, `lv2:enumeration`, `lv2:integer`, `lv2:toggled`, `pprops:logarithmic`). The controller's catalog already reads them.

### GraphicEQ page

Add a `graph` for plugins that are best shown as a curve. The graph replaces the big preset band, and the tiles become compact:

```python
lcd.update(
    graph={"values": gains_31, "min": -12, "max": 12,
           "highlight": [8, 11],                            # bands on the knobs (first, last)
           "labels": [[0, "20"], [7, "100"], [17, "1k"], [27, "10k"]]},
    graph_note="GraphicEQ · bands 9–12",
    params=[{... "band": 8}, {... "band": 9}, {... "band": 10}, {... "band": 11}],
)
lcd.update(graph=None)              # back to the normal play screen
```

### Other keys for `update`

`screen` (`"play"`, `"boot"`, `"test"`), `bypass_note` (sub-line when bypassed, default "Dry signal · effect bypassed"), `boot={"steps": [["Audio", "ok"], ["Plugin host", "wait"]], "note": "…"}` (status `ok` / `wait` / `fail` / `pending`).

## Themes and boot animation

Nine colour themes, one per melon of the Melon branding: `watermelon` (default, the original design), `canary-melon`, `honeydew`, `cantaloupe`, `santa-claus-melon`, `charentais-melon`, `blood-melon`, `gothic-melon`, `synthwave-melon`. Pick one in the app (**Setup › Screen theme**); the controller sends it with every full update and melon-display remembers it in `~/.config/melon-display/theme`, so the next boot animation is already in that melon. Status colours (in tune / level OK green, edited / out of tune amber, BYPASS red) are the same in every theme; Blood Melon's BYPASS bar is white because its accent is red. Details: [LCD GUI design §3.1](../../docs/lcd-gui-design.md#31-themes-2026-12-12).

```python
lcd.update(theme="gothic-melon")    # switch now (unknown names = Watermelon)
lcd.send({"op": "boot_anim"})       # play the boot animation once over the current screen (preview)
```

Previews: [all themes](preview/themes.png) · [boot animation in every melon](preview/boot-themes.png).

Try a theme without the controller: `python3 -m melon_display --png out/ --theme blood-melon` (also writes `boot-animation.png`), or `--demo --theme honeydew` on the LCD.

The boot animation lives in `melon_display/boot/`: one PNG sheet per melon (88 frames of 320×240, 10 per row) and `boot.json` (20 fps, frames 0–47 = 2.4 s intro played once, 48–87 = 2.0 s loop repeated until the controller is up). The frames come from `E:\ai-projects\melon-branding\boot-animation\<melon>\frames` (see `boot/README.md` to add a melon).

## Files

| File | Job |
|---|---|
| `melon_display/st7789.py` | SPI driver (spidev + gpiozero), RGB565 conversion |
| `melon_display/ui.py` | Screen drawing with Pillow (design tokens, fonts, tiles, pop-up, graph); `apply_theme()` |
| `melon_display/themes.py` | The 8 melon themes: palettes and how they become the design tokens |
| `melon_display/boot/` | Boot animation sheets (one per melon) + `boot.json` timing |
| `melon_display/__main__.py` | Service: UDP listener, state, redraw at most 30 fps; `--test`, `--demo`, `--png` |
| `melon_display/client.py` | Client for the controller |
| `install.sh`, `melon-display.service`, `melon-display.default` | Installation on the Pi |

## Games

Four games on the pedal's screen, in the Melon branding and the colours of the screen theme. Each keeps its best
score in `~/.config/melon-display/<game>.json`. Shared pieces (header, message box, slice / melon / seed sprites,
knob handling) are in `melon_display/gamekit.py`.

| Game | File | Play |
|---|---|---|
| **Melon Breakout** | `breakout.py` | Bricks are melon parts: rind (two hits), band, flesh with seeds. The paddle is the mascot's half slice, the ball a seed. A broken flesh brick sometimes drops a slice: catch it for a life. 4 levels, then again faster |
| **Melon Tempest** | `tempest.py` | Look down a melon cut in 16 lanes. Seeds come up from the middle; your slice rides the rind and fires on its own. Seeds that reach the rind crawl along it towards you. Knob 4 = zapper (clears the screen once per level). Each level a new cut: Whole Melon, Cube Cut, Scalloped Rind, The Seed |
| **Melon Kaboom** | `kaboom.py` | The Mad Melon throws little melons; catch them in your stack of three slices. A miss: everything in the air goes splat, you lose a slice and the wave starts a step easier. 8 waves, more and faster melons; a slice back every 1000 points |
| **Melon Snake** | `snake.py` | A striped melon snake eats slices and grows; a golden canary melon shows up now and then for a few seconds. Turn a knob right / left to steer (quick double clicks are remembered). Don't hit the rind or yourself |

- **Start:** pedal browser (hold knob 4) → press knob 2 to the **Games** tab → turn knob 1 to choose → press knob 4.
  Or the app: Setup → Screen theme → *Games on the pedal* (`{"op":"hw_set","game":"tempest"}`).
- **Play:** turn any knob to move / steer (GPIO encoders by clicks; NexFoot knobs by position, Snake by how far they
  turn) · press knob 4 to start / launch (Tempest: zapper) · knob 2 or 3 to pause · knob 1 to quit.
- The audio never waits for a game; the footswitch still bypasses (BYPASS in the header), and holding it opens the
  tuner, which ends the game. A preset change from the app or MIDI also brings the play screen back.
- melon-pedald forwards the knobs as `{"op":"game","cmd":"start"|"stop"|"turn"|"press","game"|"d"|"abs"|"k"}`;
  any `update` with a `screen` ends the game. `--png DIR` also renders frames of every game.

## Screen protection (image retention)

The LCD can hold a faint ghost of a picture that stays up for hours (image retention). melon-pedald counts the
time since the last input (knobs, footswitch, MIDI, app changes, game controller) and sends `{"op":"saver"}`:

- **Screen saver** (default after 5 min): a half slice drifting slowly over black, turning into the next melon
  every 40 s (`melon_display/saver.py`, 5 frames a second).
- **Screen off** (default after 30 min): the panel is switched off (ST7789 display off + sleep). The backlight is
  wired to power on this module, so it stays lit, but the panel no longer holds a picture.
- **Pixel shift** (default on): every normal screen moves by up to one pixel every 3 minutes.
- The first knob turn / press / pad button only wakes the screen; the footswitch, MIDI and the app act at once.
  Never in the tuner, a game, the save / file screens, or while recording.
- Set in the app: Setup → Screen saver (saver Off/2/5/10/30 min, screen off Off/15/30/60 min, pixel shift),
  `{"op":"hw_set","saver":5,"screen_off":30,"shift":true}`; kept in `~/.config/melon-pedald/hardware.json`.
