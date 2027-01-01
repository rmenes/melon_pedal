#!/usr/bin/env bash
# Puts a new program on the ESP32 screen from the pedal itself, with the screen on one of its USB sockets.
#   sudo bash flash.sh melon-panel-flash.bin
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash flash.sh FILE.bin"; exit 1; }
BIN="${1:-}"
[ -s "$BIN" ] || { echo "Usage: sudo bash flash.sh melon-panel-flash.bin"; exit 1; }
shopt -s nullglob
PORTS=(/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_*)
[ "${#PORTS[@]}" -eq 1 ] || { echo "Expected one ESP32-S3 on USB, found ${#PORTS[@]}."; exit 1; }
command -v esptool >/dev/null || apt-get install -y --no-install-recommends esptool

was=$(systemctl is-active melon-panel || true)
trap '[ "$was" != active ] || systemctl start melon-panel' EXIT
systemctl stop melon-panel 2>/dev/null || true
esptool --chip esp32s3 --port "${PORTS[0]}" write_flash 0x0 "$BIN"
echo "Done. If the screen stays dark, press RESET on the board."
