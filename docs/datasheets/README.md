# Datasheets

## GMT020-02 — 2.0" TFT LCD (ST7789, 240 × 320), used in the V1 PoC

| File | What it covers |
|---|---|
| [GMT020-02-lcd-panel.pdf](GMT020-02-lcd-panel.pdf) | Bare glass panel only (ShenZhen GoldenMorning, V1 2024-01-29): outline 34.6 × 47.8 × 2.03 mm, active area 30.6 × 40.8, pinout of the 22-pin ribbon, electrical, backlight (3.2 V / 60 mA), timing. **No carrier-PCB dimensions.** |
| [GMT020-02-module-drawing.png](GMT020-02-module-drawing.png) | The module as sold (panel on the 7-pin carrier PCB). This is the one the enclosure uses. |

**Module drawing, in numbers** (portrait, header at the top; mm):
- PCB 37.25 × 62.00 (±0.20), 1.2 thick.
- Mounting holes Ø2.50: 28.00 apart across, 58.00 apart along; 4.5 from the left edge, 2.0 from the top and bottom edges. Screws: **M2 × 4** pan head (self-tapping for plastic, or machine screws into the printed pilot holes).
- Backlight / glass 35.70 × 51.20, starting 5.6 from the top (header) edge; glass top **2.20 ±0.10** above the PCB front.
- Active area 30.6 × 40.8, starting 2.44 below the backlight top (8.04 from the PCB top edge), so it sits 2.56 mm towards the header end of the board.
- Header: 7 pins, 2.54 pitch (15.24 across), between the two top holes; pins out of the back, 12.10 max total height.

Used in `hardware/enclosure/usb-audio/make_poc_enclosure.py` (`LCD_*` parameters).
