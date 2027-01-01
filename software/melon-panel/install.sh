#!/usr/bin/env bash
# Installs melon-panel (the ESP32 touch screen's service) on the pedal. The small LCD keeps working beside it.
# Run from this folder:  sudo bash install.sh      Re-run it after every update.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash install.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-}"
[ -n "$RUN_USER" ] && [ "$RUN_USER" != root ] || { echo "Run with sudo from your normal user"; exit 1; }
DEST=/opt/melon-panel

# value texts, themes and Pillow come from there
[ -d /opt/melon-display/melon_display ] || { echo "Install melon-display first (its install.sh)."; exit 1; }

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
sleep 3
systemctl --no-pager --lines=5 status melon-panel.service || true
