#!/usr/bin/env bash
# Melon Desktop: take it out again. The HDMI tab disappears from the pedal's menu; the pedal is not touched.
#
#   sudo ./uninstall.sh               # remove the desktop; the Debian packages stay
#   sudo ./uninstall.sh --packages    # also remove the packages it installed
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
systemctl stop melon-desktop.service 2>/dev/null || true
rm -f /etc/systemd/system/melon-desktop.service /etc/polkit-1/rules.d/50-melon-desktop.rules
rm -rf /opt/melon-desktop
systemctl daemon-reload
if [[ "${1:-}" == --packages ]]; then
  apt-get remove -y labwc waybar swaybg seatd foot pcmanfm chromium
fi
echo "Melon Desktop removed. The pedal needs no restart."
