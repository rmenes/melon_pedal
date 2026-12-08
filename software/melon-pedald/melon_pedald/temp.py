"""Pi CPU temperature (for the LCD header and the apps)."""

THERMAL = "/sys/class/thermal/thermal_zone0/temp"


def cpu_temp(path=THERMAL):
    """CPU temperature in degrees C, or None where there is no sensor (a desktop test run)."""
    try:
        with open(path) as f:
            return round(int(f.read().strip()) / 1000.0, 1)
    except (OSError, ValueError):
        return None
