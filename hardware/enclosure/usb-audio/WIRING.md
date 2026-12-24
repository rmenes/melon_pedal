# Melon Pedal V1: wiring

For the V1 build (Pi 4 + external USB audio interface). It does not apply to V2: the knob push switches use GPIO 18-21, which the HiFiBerry needs for audio.

![V1 wiring diagram](wiring-v1.png)

Connect everything with the power off and USB-C unplugged. The numbers are the **physical pins** on the Pi's header (1 to 40), with the GPIO (BCM) number in brackets. They are the defaults in `melon_pedald/gpio_input.py` and `melon_display/st7789.py`.

| Knob | A | B | Push | GND |
|---|---|---|---|---|
| 1 | 31 (GPIO 6) | 33 (GPIO 13) | 12 (GPIO 18) | 30 |
| 2 | 36 (GPIO 16) | 11 (GPIO 17) | 35 (GPIO 19) | 25 |
| 3 | 15 (GPIO 22) | 16 (GPIO 23) | 38 (GPIO 20) | 14 |
| 4 | 37 (GPIO 26) | 13 (GPIO 27) | 40 (GPIO 21) | 39 |

| Screen (GMT020-02) | Pin |
|---|---|
| GND | 20 |
| VCC | 17 (3.3 V, not 5 V) |
| SCL | 23 (GPIO 11) |
| SDA | 19 (GPIO 10) |
| RST | 18 (GPIO 24) |
| DC | 22 (GPIO 25) |
| CS | 24 (GPIO 8) |

| Part | Pins |
|---|---|
| Footswitch | 32 (GPIO 12) and 34 (GND) |
| LED | long leg (+) through its resistor to 8 (GPIO 14), short leg to 9 (GND) |
| Fan (optional, 5 V only) | red to 4 (5 V), black to 6 (GND) |

- Any GND pin works; the ones above give each part its own.
- On each knob, join the middle pin of the three-pin side to one pin of the two-pin side (push switch). One GND wire then serves both.
- If a knob turns backwards or two are swapped, fix it in the app (Setup). If the picture is upside down, turn on **Flip the screen 180°** there.
