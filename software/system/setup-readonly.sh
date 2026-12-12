#!/usr/bin/env bash
# Melon Pedal — read-only system with a writable /data partition (after Ardor's Buildroot image, see
# docs/optimization-backlog.md). Pulling the plug can then never damage the system: the root file system is
# an overlay in RAM (changes are gone after a reboot) and everything the pedal must keep lives on /data.
#
#   sudo ./setup-readonly.sh status     what is where, and whether the overlay is on
#   sudo ./setup-readonly.sh prepare    move the pedal's own data to /data (safe to run again); no reboot
#   sudo ./setup-readonly.sh enable     prepare, then switch the overlay on (reboot to use it)
#   sudo ./setup-readonly.sh disable    switch the overlay off (reboot), e.g. to update the system
#
# /data must be its own partition, mounted at boot (fstab). On the 128 GB USB drive: shrink the root
# partition with a PC (GParted), add an ext4 partition labelled "data", and add to /etc/fstab:
#     LABEL=data  /data  ext4  defaults,noatime  0  2
# The NAM / IR library (/data/media) is already there.
#
# Kept on /data (each moved once, a symlink left in its place):
#   ~/.config/melon-pedald          chain presets, last sound, hardware and audio settings
#   ~/Documents/Melon Plugins       plugin presets
#   /etc/melon-pedal/user.d         the app's buffer choices
#   /etc/NetworkManager/system-connections   Wi-Fi networks joined from the app
#   /var/lib/bluetooth              the phone's pairing
# To update the system (apt, git pull, install.sh): "disable", reboot, update, "enable", reboot.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }

USER_NAME="${SUDO_USER:-}"
[[ -n "$USER_NAME" && "$USER_NAME" != root ]] || { echo "Run with sudo from the pedal's user." >&2; exit 1; }
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
DATA=/data
KEEP=(
  "$USER_HOME/.config/melon-pedald"
  "$USER_HOME/Documents/Melon Plugins"
  "/etc/melon-pedal/user.d"
  "/etc/NetworkManager/system-connections"
  "/var/lib/bluetooth"
)

overlay_on() { grep -q ' overlay / ' /proc/mounts || grep -q 'boot=overlay' /proc/cmdline; }
data_ok() { mountpoint -q "$DATA" && [[ "$(findmnt -n -o SOURCE "$DATA")" != "$(findmnt -n -o SOURCE /)" ]]; }

status() {
  echo "overlay (read-only root): $(overlay_on && echo ON || echo off)"
  if data_ok; then
    echo "/data: $(findmnt -n -o SOURCE,FSTYPE "$DATA") ($(df -h --output=avail "$DATA" | tail -1 | tr -d ' ') free)"
  else
    echo "/data: NOT a separate partition (see the top of this script)"
  fi
  for p in "${KEEP[@]}"; do
    if [[ -L "$p" ]]; then echo "  kept   $p -> $(readlink "$p")"
    elif [[ -e "$p" ]]; then echo "  local  $p (lost after a reboot once the overlay is on)"
    else echo "  -      $p"; fi
  done
}

keep() {  # path: move to /data/keep/<path> and leave a symlink
  local p="$1" dst="$DATA/keep${1}"
  if [[ -L "$p" ]]; then return; fi
  install -d "$(dirname "$dst")"
  if [[ -e "$p" ]]; then
    if [[ -e "$dst" ]]; then
      cp -a "$p"/. "$dst"/ 2>/dev/null || true       # merge, /data wins
    else
      cp -a "$p" "$dst"
    fi
    rm -rf "$p"
  else
    install -d "$dst"
  fi
  install -d "$(dirname "$p")"
  ln -s "$dst" "$p"
  echo "  kept $p on /data"
}

prepare() {
  data_ok || { echo "/data is not a separate partition: nothing moved (see the top of this script)." >&2; exit 1; }
  overlay_on && { echo "The overlay is on: run 'disable', reboot, then 'prepare' again." >&2; exit 1; }
  install -d -o "$USER_NAME" "$DATA/keep"
  systemctl stop melon-pedal.target 2>/dev/null || true
  for p in "${KEEP[@]}"; do keep "$p"; done
  chown -R "$USER_NAME" "$DATA/keep$USER_HOME" "$DATA/keep/etc/melon-pedal/user.d"
  chmod 700 "$DATA/keep/etc/NetworkManager/system-connections"
  sync
  systemctl start melon-pedal.target 2>/dev/null || true
}

enable_overlay() {
  command -v raspi-config >/dev/null || { echo "raspi-config not found (Raspberry Pi OS only)." >&2; exit 1; }
  raspi-config nonint enable_overlayfs
  raspi-config nonint enable_bootro || true
  echo "Overlay switched on: reboot to use it (sudo reboot)."
}

case "${1:-status}" in
  status)  status ;;
  prepare) prepare; status ;;
  enable)  prepare; enable_overlay ;;
  disable)
    command -v raspi-config >/dev/null || { echo "raspi-config not found." >&2; exit 1; }
    raspi-config nonint disable_overlayfs
    raspi-config nonint disable_bootro || true
    echo "Overlay switched off: reboot, update, then 'enable' again." ;;
  *) echo "usage: $0 status|prepare|enable|disable" >&2; exit 2 ;;
esac
