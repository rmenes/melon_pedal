#!/usr/bin/env bash
# Is the ESP32 screen there, on which USB socket, and how good is the cable?   sudo bash check.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash check.sh"; exit 1; }
was=$(systemctl is-active melon-panel || true)
trap '[ "$was" != active ] || systemctl start melon-panel' EXIT
systemctl stop melon-panel 2>/dev/null || true
cd "$(dirname "$0")"
PYTHONPATH=/opt/melon-display python3 -B -m melon_panel --check
