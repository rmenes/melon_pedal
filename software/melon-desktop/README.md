# Melon Desktop

A small desktop on a monitor plugged into the pedal's HDMI port, started from the pedal's own menu. Plugging in the
cable does nothing by itself; without this folder installed the pedal has no HDMI tab.

## Install / remove (on the Pi)

    cd software/melon-desktop
    sudo bash install.sh

    sudo /opt/melon-desktop/uninstall.sh              # remove; the Debian packages stay
    sudo /opt/melon-desktop/uninstall.sh --packages   # remove the packages too

With the read-only system on, switch it off first (`software/system/setup-readonly.sh disable`, reboot).

## Use

1. Connect a monitor (micro-HDMI on a Pi 4) and a USB keyboard and mouse.
2. On the pedal: hold knob 4 (browser), press knob 2 to the **HDMI** tab, press knob 4 = **Start desktop**.
   The tab shows the monitor it found; without one it doesn't start.
3. Stop it the same way, or with **Close desktop** on the monitor (panel, or right-click on the background).

The desktop opens empty, with a **Pedal editor** icon for the pedal's web editor. The panel and the right-click menu also have
Browser (Chromium), Files (PCManFM) and Terminal (foot). The pedal's own screen, knobs and footswitch work as always
while it runs, and it keeps running when you go back to playing. Before it is started (and after it is stopped) a
monitor shows the Pi's text login.

## How it works

| | |
|---|---|
| Menu tab, start / stop, monitor detection (`/sys/class/drm`) | `melon-pedald/melon_pedald/hdmi.py` |
| Service, never enabled at boot | `melon-desktop.service` |
| Start script, browser wrapper | `bin/` |
| Window manager (labwc), panel and desktop icon (waybar) | `config/` |

- The guitar comes first: the desktop runs on CPU cores 0-1 (audio has 2-3) at low priority, and is the first thing
  the system closes when memory runs out. Memory speed and the graphics chip are still shared, so a heavy web page can
  cost some DSP headroom: a sound close to the limit may crackle.
- The desktop is silent. Its programs get a "null" sound device, so none of them can take the audio interface from
  JACK, and the installer refuses to bring in PipeWire or PulseAudio.
- `seatd` gives the desktop the screen, keyboard and mouse without a login. Whoever has a keyboard on the pedal
  while the desktop runs has a terminal as the pedal's user.

Does not start? `journalctl -u melon-desktop -b`.
