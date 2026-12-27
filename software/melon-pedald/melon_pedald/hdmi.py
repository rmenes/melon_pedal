"""The HDMI tab of the pedal's browser: starts and stops Melon Desktop (software/melon-desktop), a window manager on
the monitor plugged into the pedal.

The desktop is its own service (melon-desktop.service). It never starts by itself: plugging in a cable does
nothing until it is chosen here. The pedal keeps working on its own screen while the desktop runs, and the
desktop keeps running when this controller restarts. The polkit rule of its installer allows the start and stop.

Easy to remove: without the service file the tab is gone. Nothing else changes.
"""
import glob
import os
import subprocess
import threading
import time

UNIT = "melon-desktop.service"
UNIT_FILE = "/etc/systemd/system/" + UNIT
DRM = "/sys/class/drm"
CONFIRM = 3.0                  # a desktop that is still up after this many seconds has started


def installed():
    return os.path.isfile(UNIT_FILE)


def _read(path):
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def monitor():
    """The monitor on an HDMI port: its preferred size ("1920x1080"), "connected" if unknown, None without one."""
    for d in sorted(glob.glob(os.path.join(DRM, "card*-HDMI-A-*"))):
        if _read(os.path.join(d, "status")).strip() == "connected":
            modes = _read(os.path.join(d, "modes")).split()
            return modes[0] if modes else "connected"
    return None


def _systemctl(*args):
    """(ok, output or error text)"""
    try:
        r = subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return r.returncode == 0, (r.stdout.strip() if r.returncode == 0 else r.stderr.strip())


def running():
    ok, out = _systemctl("show", "-p", "ActiveState", "--value", UNIT)
    return ok and out in ("active", "activating", "deactivating")


class Desktop:
    def __init__(self, pedal):
        self.pedal = pedal
        self.on = False
        self.busy = ""           # "starting" | "stopping" while systemd works
        self.failed = False      # the last start did not work
        self.monitor = None
        self._watching = False

    def open(self):
        """The tab was opened: read the state, and keep it fresh while the tab is on the screen."""
        self.failed = False
        self.on, self.monitor = running(), monitor()
        if not self._watching:
            self._watching = True
            threading.Thread(target=self._watch, daemon=True, name="hdmi-watch").start()

    def state(self):
        return self.busy or ("on" if self.on else "failed" if self.failed else "off")

    def rows(self):
        """(id, name, info) per line of the tab"""
        return [("desktop", "Stop desktop" if self.on else "Start desktop", self.state()),
                ("monitor", "Monitor", self.monitor or "not connected")]

    def toggle(self):
        """Start or stop the desktop. Returns a message when it can't."""
        if self.busy:
            return ""
        self.monitor = monitor()
        if not self.on and self.monitor is None:
            return "No monitor on HDMI: plug one in first"
        self.failed = False
        self.busy = "stopping" if self.on else "starting"
        threading.Thread(target=self._switch, args=(not self.on,), daemon=True, name="hdmi-switch").start()
        return ""

    def _switch(self, on):
        ok, err = _systemctl("start" if on else "stop", UNIT)
        if on and ok:
            time.sleep(CONFIRM)
        up = running()
        self.pedal.safely(self._switched, on, up, err if not ok else "")

    def _switched(self, wanted, up, err):
        self.busy, self.on = "", up
        self.failed = wanted and not up
        if up != wanted:
            self.pedal.notice(f"HDMI desktop did not {'start' if wanted else 'stop'}"
                              f" ({err or 'see: journalctl -u melon-desktop'})")
        else:
            print(f"*** HDMI desktop {'on' if up else 'off'} ***")
        self._show()

    def _visible(self):
        return self.pedal.mode == "browse" and self.pedal.tab == "hdmi"

    def _show(self):
        if self._visible():
            self.pedal.show_menu()

    def _watch(self):
        """Once a second while the tab is open: a monitor plugged in, or the desktop closed from its own menu."""
        while True:
            time.sleep(1)
            on, mon = running(), monitor()
            with self.pedal.lock:
                if not self._visible():
                    self._watching = False
                    return
                if self.busy:
                    on = self.on
                if (on, mon) != (self.on, self.monitor):
                    self.on, self.monitor = on, mon
                    self._show()
