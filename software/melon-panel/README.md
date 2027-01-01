# melon-panel: the pedal's screen on an ESP32 touch board

Shows the preset name and the four knob values on the **Waveshare ESP32-S3-Touch-LCD-3.5B** (480 × 320, the screen chosen for V2), connected to the Pi over USB. The small LCD keeps working beside it, so it can be tried on a V1 pedal.

![Four sample screens](preview/screens.png)

```
melon-pedald ──UDP 5600──► melon-display ──SPI──► small LCD
             └─UDP 5601──► melon-panel ───USB──► ESP32-S3 ──► 3.5" screen
```

The pictures above come from the simulator, not from a photo of the board.

**Shows now:** preset number and name, EDITED, plugin and page, the four knobs (name, value, bar), bypass, bank, scene, page dots, MIDI, temperature, DSP load, REC / LOOP time, CLIP, all nine themes. In the menus it shows the selected line in large letters.
**Later:** full lists, the tuner, the save screen, the chain strip, EQ graph, games, and touch. The small LCD still has all of them (except touch).

## 1. Put the program on the board (Windows, once)

You need the file `melon-panel-flash.bin` and a **USB-C data cable**. The factory program on the board is replaced; Waveshare's original can be put back the same way with [their file](https://github.com/waveshareteam/ESP32-S3-Touch-LCD-3.5B/tree/main/firmware).

1. Connect the board to the PC.
2. Open <https://espressif.github.io/esptool-js/> in **Chrome or Edge**. Nothing has to be installed, and the file stays on your PC.
3. In the **Program** part, press **Connect** and pick **USB JTAG/serial debug unit**.
   If it is not in the list or the connection fails: hold **BOOT** on the board, press and release **RESET**, release **BOOT**, and try again.
4. Set **Flash Address** to `0x0`, choose `melon-panel-flash.bin`, and press **Program**. Wait until the text says that it is done.
5. Press **RESET** on the board. The screen shows **Melon Pedal, Waiting for the pedal**.
   The picture is upright with the USB-C socket on the **left**: that is how the board sits in the V2 lid, with its pin header towards the knobs.
6. Press **BOOT** once: a sample screen appears. Press it again to go back.

If the picture works at this point, the board is fine and the rest is about the Pi.

## 2. Install on the Pi

From PowerShell:

```powershell
cd E:\ai-projects\melon_pedal\software
ssh rmenes@melon-pedal.local mkdir -p melon-panel
scp -r melon-panel/melon_panel melon-panel/install.sh melon-panel/check.sh melon-panel/flash.sh melon-panel/add-panel-port.py melon-panel/melon-panel.service melon-panel/melon-panel.default rmenes@melon-pedal.local:~/melon-panel/
```

Connect the board to one of the Pi's **USB-A** ports. The same cable powers it. Then on the Pi:

```bash
cd ~/melon-panel && sudo bash install.sh
```

The installer doesn't replace `melon-pedald`: if the installed version doesn't know the screen yet, it adds one line to its `display.py` (the old file stays as `display.py.before-panel`) and restarts it. The small LCD is not touched.

The screen follows the pedal now. It may be unplugged and plugged in again at any time.

| What | Command |
|---|---|
| Is the screen found, is the cable good? | `sudo bash check.sh` (10 s) |
| Messages | `journalctl -u melon-panel -f` |
| Upside down, brightness | `sudo nano /etc/default/melon-panel`, then `sudo systemctl restart melon-panel` |
| New program for the board, without the PC | `sudo bash flash.sh melon-panel-flash.bin` |
| Remove | `sudo systemctl disable --now melon-panel` |

`flash.sh` matters for V2: in the closed box the board's own USB-C socket can't be reached.

## 3. To check on the desk, for V2

- **Does the board start by itself?** Unplug it, wait ten seconds and plug it in. Waveshare's manual says to press PWR to switch it on. Inside the box nobody can press that button, so the picture must come without it.
- **Does the Pi's USB-C socket work as the screen's port?** This is the plan for the finished box, and it is untested. It needs the Pi powered through its **5 V and GND header pins** (2 and 6) from a good 5 V / 3 A supply.
  1. Add these two lines at the end of `/boot/firmware/config.txt`: `[all]` and `dtoverlay=dwc2,dr_mode=host`.
  2. Shut the pedal down and unplug its USB-C power. **Never connect a power supply to the USB-C socket during this test.**
  3. Connect the screen to the Pi's USB-C socket with a **USB-C to USB-C data cable**, then power the Pi through the header pins. Check the polarity first: these pins have no protection.
  4. Run `sudo bash check.sh`. It must say **the Pi's USB-C socket (host mode)** and **The link is good**.
  5. To go back, remove the line from `config.txt`, shut down, and power the Pi by USB-C as before.

  If it fails, the other way is a cable to one of the USB-A ports.
- **Noise:** listen at high gain with the screen on and off. Its backlight runs at 40 kHz, and Wi-Fi and Bluetooth of the ESP32 are never switched on.

## 4. Messages

One JSON object per line, UTF-8, both ways, over the ESP32-S3's own USB serial port (GPIO 19 / 20). The Pi works out every text, colour and bar position; the board only draws. The board ignores types it doesn't know, so new ones can be added on the Pi first.

| Pi → screen | Fields |
|---|---|
| `hello` | sent every second until the screen answers with its own |
| `ping` | every second, `n` optional; the screen answers `pong`. After 4 s without a message it shows "Waiting for the pedal" |
| `setup` | `flip`, `light` (0-100) |
| `theme` | colours by name, `"LIME":"A6E07A"` (the tokens of `melon_display/themes.py`) |
| `head` | `bank`, `scene`, `page`, `pages`, `mid` (`[text, colour]` or null), `right` (list of `[text, colour]`) |
| `play` | `num`, `name`, `sub`, `edited`, `bypass`, `knobs`: four of `{label, text, unit, f}` or null; `f` is the bar, 0-1. Choices have `n` and `i` (place `i` of `n`) in place of `f` |
| `knob` | `k` (0-3), `text`, `unit`, `f` or `n` / `i`, `pop` (highlight for 1 s) |
| `card` | `title`, `right`, `text`, `sub`: one thing in large letters, for screens that aren't drawn yet |

| Screen → Pi | Fields |
|---|---|
| `hello` | `panel` ("melon"), `proto`, `fw`, `w`, `h`. Sent at start, as an answer, and after a broken line; the Pi then sends everything again |
| `pong` | `n` |

## 5. Build and test

Only needed to change the screen program. GitHub builds it for every push (workflow **Pedal touch screen**, artifact `melon-panel-flash`).

```bash
pip install fonttools numpy pillow && bash tools/prepare.sh            # LVGL, fonts (needs Node)
cmake -S sim -B sim/build && cmake --build sim/build -j          # the screen on a PC
python3 -m unittest discover -s tests                            # the service against the simulated screen
cd firmware && idf.py build && idf.py merge-bin -o melon-panel-flash.bin      # ESP-IDF 5.5
```

| File | Job |
|---|---|
| `melon_panel/state.py` | pedal state → messages, only what changed |
| `melon_panel/link.py` | finds the board, reconnects, sends and reads lines |
| `firmware/components/panel_ui/panel.c` | the screens (LVGL); the same code runs in the simulator |
| `firmware/main/board.c` | display, reset line, backlight, button of this board |
| `sim/main.c` | simulator: lines in, picture files out |

Another screen is one more message type: build it in `state.py`, draw it in `panel.c`, look at it in the simulator.
