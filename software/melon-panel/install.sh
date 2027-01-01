#!/usr/bin/env bash
# Installs melon-panel (the ESP32 touch screen's service) on the pedal. The small LCD keeps working beside it.
# Run from this folder:  sudo bash install.sh      Re-run it after every update.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash install.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-}"
[ -n "$RUN_USER" ] && [ "$RUN_USER" != root ] || { echo "Run with sudo from your normal user"; exit 1; }
DEST=/opt/melon-panel

if grep -q ' overlay / ' /proc/mounts || grep -q 'boot=overlay' /proc/cmdline; then
    echo "The system is read-only now, so the installation would be gone after a restart. First:"
    echo "  sudo bash ~/melon-system/setup-readonly.sh disable && sudo reboot"
    exit 1
fi

# value texts, themes and Pillow come from there
[ -d /opt/melon-display/melon_display ] || { echo "Install melon-display first (its install.sh)."; exit 1; }
(cd "$HERE" && PYTHONPATH=/opt/melon-display python3 -B -c "import melon_panel.__main__") ||
    { echo "The installed melon-display is too old for this. Update it first."; exit 1; }

echo "== files -> $DEST"
mkdir -p "$DEST"
rm -rf "$DEST/melon_panel"
cp -r "$HERE/melon_panel" "$DEST/"
[ -f /etc/default/melon-panel ] || cp "$HERE/melon-panel.default" /etc/default/melon-panel

echo "== service (user $RUN_USER)"
usermod -aG dialout "$RUN_USER"
sed "s/__USER__/$RUN_USER/" "$HERE/melon-panel.service" > /etc/systemd/system/melon-panel.service
systemctl daemon-reload
systemctl enable melon-panel.service
systemctl restart melon-panel.service

echo "== controller"
PEDALD="$(systemctl show -p WorkingDirectory --value melon-pedald.service 2>/dev/null || true)"
if [ -d "$PEDALD/melon_pedald" ]; then
    RESULT="$(python3 -B "$HERE/add-panel-port.py" "$PEDALD")" || RESULT=failed
    echo "$PEDALD: $RESULT"
    if [ "$RESULT" = changed ]; then
        echo "restarting the controller (the sound stops for a few seconds)"
        systemctl restart melon-pedald.service
    fi
else
    echo "melon-pedald.service was not found: the screen will wait for it"
fi
sleep 3
systemctl --no-pager --lines=5 status melon-panel.service || true
