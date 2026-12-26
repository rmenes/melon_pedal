"""The pedal's own controls on the Pi's GPIO pins (PoC V1 / V2): 4 EC11 rotary encoders with push,
the footswitch and the LED.

- Encoders 1-4 act like NexFoot knobs A-D: turn, press and hold (0.7 s) do the same things.
  Which physical encoder (and push switch) drives which knob, and its direction, is a setting
  (hardware.py, set from the app's Setup screen); this module only reports physical encoder 0-3.
  They are relative (no pick-up): a click moves the parameter one step from where it is;
  turning fast moves it faster. Lists and switches move one option per click.
- Footswitch: press = bypass the whole pedal on/off. Hold (0.7 s) = tuner with the output muted
  (Melon Tuner on its own mod-host instance; encoder 1 = tuning; press the footswitch or a knob to leave).
- LED: on while the effect is on, off when bypassed, blinking in the tuner, a short flash on a clip.
- Footswitch 2 (V2 with two footswitches, optional, --gpio-footswitch2): press = next scene, hold = previous
  scene; or, with the hardware setting fs2 = "player", press = play / stop the player's take (on the way down,
  so it starts on the beat), hold = once / loop. Footswitch 1 with fs1 = "player": press = play / stop. LED 2 (--gpio-led2): on while a scene is in use.

Needs python3-gpiozero (part of Raspberry Pi OS). Pins are BCM numbers, wiring in the PoC V1 build guide.
Pull-ups are the Pi's internal ones: a switch connects its pin to GND.
"""
import threading
import time

# (A, B, push) of encoders 1-4 = knobs A-D. "A" is the leg that makes clockwise count up.
ENCODERS = [(6, 13, 18), (16, 17, 19), (22, 23, 20), (26, 27, 21)]
ENCODERS_TEXT = ",".join(":".join(map(str, e)) for e in ENCODERS)
FOOTSWITCH = 12
LED_PIN = 14
FOOTSWITCH2 = 0           # V2 two-footswitch lid: GPIO 7 (pin 26); 0 = none
LED2_PIN = 0              # direct GPIO pin for LED 2 (0 = none)
FOOT_HOLD = 0.7


def parse_pins(text):
    """'6:13:18,16:17:19,...' -> [(6, 13, 18), (16, 17, 19), ...] (1 to 4 encoders)."""
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        nums = [int(x) for x in part.split(":")]
        if len(nums) != 3:
            raise ValueError(f"encoder pins must be A:B:push, got {part!r}")
        out.append(tuple(nums))
    if not 1 <= len(out) <= 4:
        raise ValueError("1 to 4 encoders (knobs A-D)")
    return out


class GpioControls:
    def __init__(self, pedal, encoders=ENCODERS, footswitch=FOOTSWITCH, led=LED_PIN, footswitch2=FOOTSWITCH2,
                 led2=LED2_PIN):
        from gpiozero import LED, Button, RotaryEncoder   # ImportError / pin errors go to the caller
        self.pedal = pedal
        self.devices = []
        self.last = [0.0] * len(encoders)
        try:
            for k, (a, b, sw) in enumerate(encoders):
                enc = RotaryEncoder(a, b, max_steps=0)
                enc.when_rotated_clockwise = lambda k=k: self._turn(k, +1)
                enc.when_rotated_counter_clockwise = lambda k=k: self._turn(k, -1)
                btn = Button(sw, bounce_time=0.02)
                btn.when_pressed = lambda k=k: self._press(k, True)
                btn.when_released = lambda k=k: self._press(k, False)
                self.devices += [enc, btn]
            if footswitch:
                foot = Button(footswitch, bounce_time=0.03, hold_time=FOOT_HOLD)
                foot.when_pressed = self._foot
                foot.when_held = self._foot_hold
                foot.when_released = self._foot_up
                self.devices.append(foot)
            if footswitch2:
                try:
                    foot2 = Button(footswitch2, bounce_time=0.03, hold_time=FOOT_HOLD)
                except Exception as e:      # e.g. GPIO 7 still taken by SPI (CE1): keep the other controls
                    print(f"! footswitch 2 (GPIO {footswitch2}) off: {e!r}. GPIO 7 needs "
                          "dtoverlay=spi0-1cs in /boot/firmware/config.txt (frees SPI CE1), then a reboot")
                else:
                    foot2.when_pressed = self._foot2
                    foot2.when_held = self._foot2_hold
                    foot2.when_released = self._foot2_up
                    self.devices.append(foot2)
                    self._foot2_held = False
            self.led = LED(led) if led else None
            try:
                self.led2 = LED(led2) if led2 else None
            except Exception as e:
                print(f"! LED 2 (GPIO {led2}) off: {e!r}")
                self.led2 = None
        except Exception:
            self.close()
            raise
        self._stop = threading.Event()
        if self.led2:
            self.devices.append(self.led2)
        if self.led or self.led2:
            if self.led:
                self.devices.append(self.led)
            threading.Thread(target=self._led_loop, daemon=True, name="gpio-led").start()

    def _turn(self, k, delta):
        now = time.monotonic()
        dt, self.last[k] = now - self.last[k], now
        accel = 4 if dt < 0.03 else 2 if dt < 0.08 else 1
        self.pedal.safely(self.pedal.hw_turn, k, delta, accel)

    def _press(self, k, down):
        self.pedal.safely(self.pedal.hw_press, k, down)

    def _foot(self):
        self.pedal.safely(self.pedal.foot_press)

    def _foot_up(self):
        self.pedal.safely(self.pedal.foot_release)

    def _foot_hold(self):
        self.pedal.safely(self.pedal.foot_hold)

    # footswitch 2: the scene changes on release (a hold goes back instead), so a hold never also steps forward
    def _foot2(self):
        self._foot2_held = False
        self._foot2_used = False
        try:
            with self.pedal.lock:
                self._foot2_used = bool(self.pedal.foot2_down())
        except Exception as e:
            print(f"! footswitch 2: {e!r}")

    def _foot2_hold(self):
        self._foot2_held = True
        self.pedal.safely(self.pedal.foot2_hold)

    def _foot2_up(self):
        if not self._foot2_held and not getattr(self, "_foot2_used", False):
            self.pedal.safely(self.pedal.foot2_press)

    def _led_loop(self):
        lit = lit2 = None
        while not self._stop.wait(0.05):
            if self.pedal.tuner_block is not None:
                want = int(time.monotonic() * 4) % 2 == 0     # blink (2 Hz) in the tuner
            else:
                want = not self.pedal.bypassed
                if time.monotonic() < getattr(self.pedal, "clip_until", 0.0):
                    want = not want                           # clip: a short flash
            if self.led and want != lit:
                lit = want
                self.led.value = want
            want2 = getattr(self.pedal, "scene", None) is not None
            if self.led2 and want2 != lit2:
                lit2 = want2
                self.led2.value = want2

    def close(self):
        if getattr(self, "_stop", None):
            self._stop.set()
        for d in self.devices:
            try:
                d.close()
            except Exception:
                pass
        self.devices = []
