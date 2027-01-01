# Melon Effects Pedal — Hardware Architecture (v0.5)

Raspberry Pi 4 Model B (8 GB) running Raspberry Pi OS, hosting Melon Plugins (LV2).

**Power change (2027-01-01):** V2 takes **5 V from USB-C** (pedalboard supply such as the CIOKS DC7 v2) instead of a 9 V jack. §7 is updated; the 3.5" touch screen board replaces the 2.8" screen in the [enclosure](../hardware/enclosure/hifiberry-wedge/README.md).
**v0.5 changes (2026-11-24):** bigger **2.8" ILI9341 SPI screen (320×240, same resolution as before)** in the middle of the lid · the **four knobs move to a 2 × 2 grid at the back** (like the PoC) · footswitch and LED move forward. Enclosure generator updated (`hardware/enclosure/hifiberry-wedge`, v0.3 layout).
**v0.4 changes (2026-11-17):** the Pi's micro-SD slot is broken → **boot + file system on a low-profile USB 3 flash drive (128 GB, bought)** · USB ports now reached through a **required side-wall cut-out** · power budget updated.
**v0.3:** all connectors **top-mounted** (back edge) for pedalboard use: IN, OUT, MIDI IN, MIDI OUT, DC · new **I/O board** carrying all jacks + analog + MIDI + power · Pi rotated 90° · enclosure ~100 W × 135 L × 65 H mm.
**v0.2:** stereo TRS in/out · 3.5 mm TRS MIDI (Type A) · encoders · 9 V / 1.5 A supply checked.

![Render](images/render-hero.png)

---

## 1. Key decisions

| Area | Decision |
|---|---|
| Audio converter | **HiFiBerry DAC2 ADC Pro** HAT (PCM1863 ADC / PCM5122 DAC, stereo, 24-bit/192 kHz, ADC PGA −12…+32 dB) |
| Audio I/O | **Stereo IN / OUT** on 6.35 mm TRS (Tip = L, Ring = R, Sleeve = GND); mono TS cables work (§3.6) |
| Connector placement | **All jacks top-mounted** on the back edge, one row, on a single PCB (I/O board) |
| Hi-Z / Low-Z | On the I/O board: 2 × OPA2134 → 2 Hi-Z input buffers (~1.1 MΩ) + 2 low-Z output buffers (~470 Ω) |
| Bypass | 2 × DPDT signal relays (one per channel), unpowered = true bypass |
| MIDI | MIDI IN + MIDI OUT on 3.5 mm TRS **Type A** (Boss standard). Pi UART3, 31 250 baud. OUT = software OUT/THRU or hardware THRU (jumper) |
| Knobs | 4 × EC11 rotary encoders with push switch |
| Display | **3.5" touch, 480×320:** Waveshare ESP32-S3-Touch-LCD-3.5B, out of its case. It draws the screen itself and talks to the Pi over USB (its program is not written yet) |
| Control pins | Everything goes straight to Pi pins (§5). No MCP23017: the touch screen board uses USB, which frees the five pins of the old SPI screen |
| Storage / boot | **128 GB low-profile USB 3 flash drive** (bought; room for growth) (Samsung FIT Plus or SanDisk Ultra Fit) in a blue USB 3 port. The Pi 4's micro-SD slot is broken and unused |
| Power | **5 V / 3 A from USB-C** (worst case ≈ 1.9 A incl. USB drive); a small 5 → 9 V converter feeds the analog stages |
| Enclosure | 3D-printed **wedge**, 100 W × 135 L mm, **40 mm high at the front → 65 mm at the back** (BOSS 200-series style): tray + sloped lid, side cut-out for USB. See [enclosure](../hardware/enclosure/hifiberry-wedge/README.md) |

---

## 2. Block diagram

```
   Back edge (top-mounted jacks) ─────────────────────────────────────────
   OUT TRS   USB-C   MIDI OUT   MIDI IN   IN TRS
     │         │        │          │        │
┌────┴─────────┴────────┴──────────┴────────┴───────────────────────┐
│ I/O BOARD                                                          │
│  power protection + 9V boost  │ MIDI OUT buf │ MIDI IN opto │ IN buffers │
│  OUT buffers + relays K1/K2   │   THRU jumper                           │
└───────────────┬──────────────────────────────┬────────────────────┘
                │ 5V, GPIO ribbon               │ shielded audio L/R in+out
┌───────────────▼──────────────────────────────▼────────────────────┐
│ Raspberry Pi 4 (rotated: 85 mm side across the width)              │
│  + HiFiBerry DAC2 ADC Pro (I2S/I2C)                                │
│  + USB 3 boot drive ──► through right side-wall cut-out            │
└───────────────┬────────────────────────────────────────────────────┘
                │ ribbon/flat cable
┌───────────────▼────────────────────────────────────────────────────┐
│ CONTROL BOARD (under lid): 4 encoders, 2 footswitches, 2 LEDs      │
└────────────────────────────────────────────────────────────────────┘
   Front: soft-touch footswitch (wired to GPIO 12)
```

---

## 3. Analog circuits (on the I/O board)

U1 = OPA2134 (input buffers L/R), U2 = OPA2134 (output buffers L/R). TL072 acceptable on a budget. Avoid NE5532.

### 3.1 Supply + reference
- 9 V from the boost converter (§7.2) → 100 Ω → **9V_A**, 220 µF + 100 nF to AGND.
- **Vref** = 9V_A via 10 k / 10 k, 47 µF + 100 nF (≈4 V).
- 100 nF at each op-amp V+ pin.

### 3.2 Input buffer — per channel
```
IN tip/ring ─[relay NO]──┬── 2.2MΩ ── AGND          (anti-pop)
                         └── 100nF film ──┬── 2.2MΩ ── Vref   (bias)
                                          ├── 100pF ── AGND   (RF)
                                          └── 1kΩ ──► U1A(+) ; out → (−)
U1A out ── 10µF ──┬── 100Ω ──► HiFiBerry ADC input (header)
                  └── 100kΩ ── AGND
```
Zin ≈ 1.1 MΩ.

### 3.3 Output buffer — per channel
```
HiFiBerry DAC out ── 4.7µF ── 10kΩ ──┬── 3.3kΩ ── Vref     (÷4, −12 dB)
                                     └──► U2A(+) ; out → (−)
U2A out ── 10µF ── 470Ω ──┬──► OUT tip/ring [relay NO]
                          └── 100kΩ ── AGND
```

### 3.4 Bypass relays
- 2 × Panasonic **TQ2-5V** (DPDT, non-latching). K1 = L, K2 = R. Unpowered ⇒ IN→OUT direct.
- Driver: GPIO 14 → 1 kΩ → BC337 (100 kΩ base pulldown); coils in parallel, 1N4148 flyback each; LED + 1.5 kΩ in parallel with coils.
- Software: 10–20 ms mute ramp before switching.

### 3.5 I/O-board layout & noise rules
- **Left end (OUT + DC side):** power protection, boost converter, output buffers. **Right end (IN side):** input buffers. Keeps the switching regulator as far as possible from the Hi-Z inputs.
- Star ground at the IN jack sleeve; solid ground pour; boost converter in its own corner with its own ground return.
- Shielded or twisted pairs to the HiFiBerry headers.
- Copper foil "can" over the input-buffer area only (not the whole box, for Wi-Fi/BT).

### 3.6 Mono / stereo with TRS jacks
- Mono TS cable in IN → R shorted to ground → software *Auto/Mono/Stereo* input mode.
- Mono TS cable in OUT → R output shorted; the 470 Ω resistor protects the op-amp; software mutes R in mono mode.

---

## 4. MIDI (3.5 mm TRS, Type A)

Type A: **Tip = DIN pin 5**, **Ring = DIN pin 4**, **Sleeve = DIN pin 2 (shield)**. UART3 (`dtoverlay=uart3`): **GPIO4 = TX, GPIO5 = RX**.

### 4.1 MIDI OUT (3.3 V)
```
+3.3V ── 33Ω ──────────► Ring (pin 4)
TX (GPIO4) ─► 74LVC1G125 ── 10Ω ──► Tip (pin 5)
Sleeve ── GND
```
**J_THRU** jumper: buffer input = Pi TX (OUT/soft-THRU) or MIDI IN opto output (hardware THRU).

### 4.2 MIDI IN
```
Ring (pin 4) ── 220Ω ──► H11L1 LED anode
Tip  (pin 5) ───────────► H11L1 LED cathode
1N4148 reverse-parallel across LED; Sleeve not connected
H11L1 Vcc 3.3V (100nF), out ── 1kΩ pull-up ──► RX (GPIO5)
```

---

## 5. GPIO allocation (BCM)

Reserved: GPIO 0/1 (HAT EEPROM), 2/3 (I2C), 18–21 (I2S). **Verify against the HiFiBerry pinout.**

| Function | GPIO | Header pin |
|---|---|---|
| I2C SDA / SCL (HiFiBerry) | 2 / 3 | 3 / 5 |
| MIDI TX / RX (UART3) | 4 / 5 | 7 / 29 |
| Encoder push switches 1 / 2 / 3 / 4 | 8 / 10 / 11 / 24 | 24 / 19 / 23 / 18 |
| Encoder 1 A / B | 6 / 13 | 31 / 33 |
| Encoder 2 A / B | 16 / 17 | 36 / 11 |
| Encoder 3 A / B | 22 / 23 | 15 / 16 |
| Encoder 4 A / B | 26 / 27 | 37 / 13 |
| Footswitch | 12 | 32 |
| Footswitch 2 (scenes) | 7 | 26 |
| LED 2 (on while a scene is in use) | 25 | 22 |
| Relays + LED driver | 14 | 8 |
| Spare | 9, 15 | 21, 10 |
| 5 V in (from the I/O board) | — | 2, 4 |
| GND | — | 6, 9, 14, 20, 25, 30, 34, 39 |

The switches connect their pin to GND and use the Pi's internal pull-ups. SPI must be **off** (`dtparam=spi=off`), because GPIO 7–11 are used as plain pins. Encoder A/B: 10 kΩ pull-ups + 10 nF. Serial console disabled. Start melon-pedald with these pins (no code change needed):

```
--gpio-encoders 6:13:8,16:17:10,22:23:11,26:27:24 --gpio-footswitch2 7 --gpio-led2 25
```
**Link to the touch screen board (to test):** the Pi's USB-A ports face out of the side wall, so use the Pi's own USB-C socket, which stays inside the box: `dtoverlay=dwc2,dr_mode=host` turns it into a USB port while the Pi is powered through the 5 V pins. The cable goes to the board's header pins 19 / 20 and GND. The fallback is a cable to one of the USB-A ports.

These are not the V1 pins: V1 has its push switches on GPIO 18–21, which the HiFiBerry needs for audio on V2.

---

## 6. Controls & display
- Encoders: Alps EC11 / Bourns PEC11R, 20–24 detents, push, 6 mm D-shaft, on the control board under the lid.
- Footswitch: soft-touch momentary SPST (short = bypass, long = next preset).
- LED: 3 mm. Display: the 3.5" touch screen board, its glass flush in the lid and held from below by two clamp bars ([enclosure](../hardware/enclosure/hifiberry-wedge/README.md)).
- Display wiring: USB and 5 V only (§5).
- Lid layout (v0.5), measured on the top surface from the centre: footswitch (0, −50), LED (0, −35), screen centre (0, −3), knobs 1/2 (∓24, 55) and 3/4 (∓24, 33) (renumbered 2026-12-08: knob 1 top-left, like tile K1 on the screen). Knob numbers are engraved beside each knob, on the outer side.

---

## 7. Power

### 7.1 Budget (worst case)
| Load | Power |
|---|---|
| Pi 4, 100 % CPU (~1.28 A @ 5 V) | 6.4 W |
| ESP32 touch screen (estimate) | 1.3 W |
| HiFiBerry | 0.3 W |
| 2 relays + LED | 0.3 W |
| MIDI, encoders | 0.1 W |
| USB 3 flash drive (while writing) | ≈ 1.0 W |
| 9V_A analog, incl. boost losses | 0.15 W |
| **Total from 5 V** | **≈ 9.6 W → ≈ 1.9 A** |

A 5 V / 3 A USB-C output (15 W) covers this average, but the regulator of §7.2 adds its losses (≈ 2.1 A in all) and short peaks can get close to 3 A. The CIOKS DC7 v2 has one; its 9 V outlets give only 660 mA each. The screen figure is an estimate: measure it.

### 7.2 Circuit (I/O board, left end)
- Round panel-mount **USB-C socket, power only, with 5.1 kΩ from CC1 and from CC2 to GND** (or a USB-C breakout that has them). Without them a USB-C to USB-C cable may give no power. Nothing asks for a higher voltage, so the supply stays at 5 V.
- **5 A mini blade fuse in a holder**, 5 V TVS (SMBJ5.0A) and 470 µF. No resettable (PPTC) fuse: see §7.3. **No series diode:** it would drop about 0.4 V.
- **5 V step-up/step-down regulator** (Pololu S13V30F5) between the fuse and the Pi, right beside the Pi. It feeds the Pi only. The screen board, relays and 5 → 9 V boost connect before it.
- Wires to the Pi: 22 AWG, **one wire per pin: 5 V on pins 2 and 4, GND on pins 6 and 9**, at most 15 cm, not through the ribbon cable or thin jumper wires. Cut the socket's own leads to about 5 cm.
- Use a short cable rated for 3 A.
- **Analog 9 V:** small 5 → 9 V boost module (e.g. MT3608, set to 9 V before connecting it), then an LC filter (47–100 µH + 220 µF + 100 nF) before the 100 Ω of §3.1. Its job is headroom: 5 V op-amps would clip on a hot guitar signal.
- **Noise (to test):** the supply's USB-C output may not be isolated from its other outlets, and the Pi shares it. Listen with high gain and the other pedals connected before the PCB is drawn. If it hums, try an isolated 5 → 9 V module for the analog side.
- Storage safety (USB drive): overlay (read-only) filesystem + small writable preset partition, so pulling the plug can't corrupt the OS.

### 7.3 Voltage drop from the socket to the Pi (calculated, not measured)
The Pi 4 warns and slows down below **4.63 V ± 5 %**, so a given board may do it anywhere from 4.40 to 4.86 V.

| Resistance, both directions | First plan | Without PPTC |
|---|---|---|
| Socket contacts (estimate) | 20 mΩ | 20 mΩ |
| Socket leads, 24 AWG (10 cm / 5 cm) | 17 mΩ | 8 mΩ |
| Fuse: 3 A PPTC (RUEF300: 20 mΩ new, up to 80 mΩ after a trip) / 5 A mini blade (17.75 mΩ + 10 mΩ holder estimate) | 20–80 mΩ | 28 mΩ |
| 22 AWG wire, 15 cm (single / one per pin) | 16 mΩ | 8 mΩ |
| Pi header pins (estimate) | 30 mΩ | 20 mΩ |
| Solder joints (estimate) | 5 mΩ | 5 mΩ |
| **Total** | **108–168 mΩ** | **89 mΩ** |

The TVS sits across the supply, so it adds no drop. Voltage at the Pi, all loads through this path and no regulator:

| Source | Load | First plan | Without PPTC |
|---|---|---|---|
| 5.0 V, good short cable (60 mΩ, estimate) | 1.9 A | 4.57–4.68 V | 4.72 V |
| | 2.5 A peak | 4.43–4.58 V | **4.63 V** |
| 5.1 V at the plug (official Pi supply) | 1.9 A | 4.78–4.90 V | 4.93 V |
| | 2.5 A peak | 4.68–4.83 V | **4.88 V** |

- With the official supply, the better parts are enough. With a 5.0 V source there is no margin left at peaks.
- V1, plugged straight into the CIOKS USB-C output with a good cable, still logged two low-voltage events in about two minutes. V2 has a similar load and a longer path, so better parts alone won't fix it.
- The regulator holds 5 V ± 3 % from any input above 2.8 V. After it only the wires and pins are left (≈ 30 mΩ), so the Pi sees about 4.9 V (4.8 V worst case). It can't add power: if the output itself cuts off near 3 A, V2 needs another supply.
- Before closing the box: run the DSP at full load for 10 minutes and check that `vcgencmd get_throttled` says `0x0`.

---

## 8. Mechanical layout

### 8.1 Back panel (top-mounted jacks), viewed from the player's position, one row
External width 100 mm; jack centres measured from the **left** edge:

```
 ┌──────────────────────────────────────────────────────────────┐
 │   (OUT)     (USB-C)   (MIDI OUT) (MIDI IN)       (IN)        │
 │  6.35 TRS    5 V       3.5 TRS    3.5 TRS      6.35 TRS      │
 └──────────────────────────────────────────────────────────────┘
     14 mm      34 mm      51 mm      66 mm        86 mm
```
- Gaps sized for **right-angle / pancake plugs** (pedalboard standard): 6.35 plug body ≤ 20 mm Ø, USB-C plug ≤ 13 mm wide, 3.5 mm plug bodies ≤ 10 mm Ø.
- Jack centre height ≈ 15–18 mm above the enclosure floor (set by the I/O board standoffs) so plugs clear the pedalboard.
- Engrave labels above each jack on the print.

### 8.2 Top view (~100 W × 135 L mm)
```
                   back edge (jacks)
        ┌──────────────────────────────────┐
        │ [ I/O BOARD ~30 mm deep ]        │  ← jacks, buffers, relays, MIDI, power
        │       (K1)          (K2)         │  ← knobs 2 × 2 above the I/O board
        │       (K3)          (K4)         │
        │----------------------------------│
        │     ┌──────────────────────┐     ├─ USB cut-out (right side wall):
        │     │   2.8" LCD 320×240   │     │  Pi USB ports + boot drive
        │     └──────────────────────┘     │
        │----------------------------------│
        │              (LED)               │
        │         [ FOOTSWITCH ]           │  ← front zone ~30 mm
        └──────────────────────────────────┘
                      front
```

### 8.3 Internal arrangement
- **Back zone (~30 mm):** I/O board on standoffs, horizontal, jacks protruding through the back wall.
- **Middle zone (~60 mm):** Pi 4 rotated so its 85 mm side runs across the width, **GPIO header facing the back** (short wiring to the I/O board). The USB/Ethernet end faces the right side wall, which has a **required cut-out** for the USB ports. The Pi's port face sits ~1 mm inside the wall, so the USB boot drive is reachable from outside (re-flash or back up without opening the pedal) and sticks out only a few mm. Keep the drive in a recessed pocket so it isn't knocked on a pedalboard. The drive cannot go fully inside: Pi + ports + drive is wider than the ~94 mm internal width. No micro-SD access needed (slot is broken). HiFiBerry on its 12 mm spacers. **Check HiFiBerry RCA/3.5 mm connector clearance against the side wall.**
- **Front zone (~35 mm):** footswitch (body ~25 mm deep) kept clear of the Pi stack.
- **Lid:** control board (encoders, footswitches, LEDs) and the touch screen board, flat cable to the Pi header area.
- **Height check:** Pi + HAT stack ≈ 40 mm from floor; control board + encoders hang ≈ 15 mm below lid; internal height ≈ 60 mm → OK.
- **Wedge (2026-11-17):** the lid slopes from 40 mm (front) to 65 mm (back).
- **Clearance with the v0.5 layout** (`make_enclosure.py --preview`): encoders 3/4 15 mm above the HiFiBerry, encoders 1/2 22 mm above the 6.35 mm jacks, footswitch 11 mm above the floor. **Tightest spot: the screen board, 2 mm above the HiFiBerry's own RCA/3.5 mm jacks** (if they sit at the USB end, to verify). Those jacks are unused (audio goes through the headers): removing them gives ~13 mm. Use wires or a right-angle header on the screen board, not straight pins pointing down.
- Aluminium bottom plate, low-profile Pi heatsink, side/bottom vents, provision for a 30 mm fan.

---

## 9. Bill of materials (v0.4)

Full shopping list with AliExpress search terms and spares: [hardware/bom/shopping-list.csv](../hardware/bom/shopping-list.csv). The prototype uses through-hole substitutes (P6KE6.8A, 74HC125) for some SMD/PCB parts below.

| Qty | Part | Notes |
|---|---|---|
| 1 | Raspberry Pi 4 B 8 GB | micro-SD slot broken |
| 1 | 128 GB low-profile USB 3 flash drive (Samsung FIT Plus / SanDisk Ultra Fit) | boot + file system; bought |
| 1 | HiFiBerry DAC2 ADC Pro | |
| 1 | Waveshare ESP32-S3-Touch-LCD-3.5B (owned as the cased 3.5B-C) | 3.5" touch screen, camera and speaker unplugged |
| 4 | EC11 encoders with switch + knobs | |
| 1 | Soft-touch momentary footswitch | |
| 2 | Panasonic TQ2-5V | |
| 1 | BC337, 3 × 1N4148 | |
| 2 | OPA2134 (or TL072) | |
| 2 | **PCB-mount 6.35 mm stereo (TRS) jacks** with threaded bushing | e.g. Neutrik NMJ6HCD2 or Lumberg/Cliff PCB type |
| 2 | **PCB-mount 3.5 mm stereo jacks** with threaded bushing | e.g. Lumberg 1503 09 / CUI SJ1-355x panel-nut type |
| 1 | **Round panel-mount USB-C socket**, power only, with CC resistors | 11–12 mm hole |
| 1 | H11L1, 74LVC1G125, 3-pin header + jumper | MIDI |
| 1 | 5 → 9 V boost module (MT3608) + 47–100 µH inductor | analog supply only |
| 1 | 5 A mini blade fuse + holder, SMBJ5.0A | no PPTC (§7.3) |
| 1 | 5 V 3 A step-up/step-down regulator, Pololu S13V30F5 | 23 × 23 × 10 mm, next to the Pi |
| — | Resistors: 2.2M ×4, 100k ×5, 10k ×10, 3.3k ×2, 1.5k, 1k ×4, 470 ×2, 220, 100 ×3, 33, 10 | |
| — | Caps: 100n film ×2, 4.7µ ×2, 10µ ×4, 47µ, 220µ, 470µ, 100n ceramic ×8, 100p ×2, 10n ×8 | |
| — | Heatsink, M2.5/M3 standoffs, 40-pin flat cable / IDC, shielded wire, copper tape, aluminium plate | |
| — | USB-C to USB-C cable rated 3 A, short; Type A TRS-MIDI cables; right-angle/pancake 6.35 TRS cables | |

---

## 10. Build plan
0. **USB boot test first:** flash Raspberry Pi OS (64-bit) to the USB drive with Raspberry Pi Imager, plug it into a blue USB 3 port, power on with no SD card. Newer Pi 4 bootloaders try USB after SD by default (BOOT_ORDER 0xf41). If it doesn't boot, the bootloader EEPROM is too old and must be updated once; that is normally done from an SD card, so it needs a workaround.
1. Bench test Pi + HiFiBerry.
2. Stereo buffers + relays on breadboard; noise test with the boost converter running and the pedalboard supply.
3. MIDI IN/OUT + UART3 loopback.
4. Touch screen board over USB; encoders, switches and footswitches with melon-pedald.
5. 5 V USB-C full-load test on the pedalboard supply (watch for the Pi's low-voltage warning).
6. **KiCad: I/O board** (jacks + analog + MIDI + power, top-mount jack row) and **control board** (lid). Jack positions from §8.1 drive the PCB outline.
7. Parametric enclosure CAD from the PCB outlines + measured parts.
8. Software phase.
