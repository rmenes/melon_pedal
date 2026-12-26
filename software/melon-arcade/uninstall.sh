#!/usr/bin/env bash
# Melon Arcade: take it out again. The pedal itself is not touched; the Games tab entry disappears.
#
#   sudo ./uninstall.sh            # remove the program; keep your games (ROMs) and saves
#   sudo ./uninstall.sh --cores    # also remove the emulators (three packages and PrBoom)
#   sudo ./uninstall.sh --purge    # also delete your saves (/data/arcade) and the ROMs folder (/data/media/ROMs)
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
CORES=0; PURGE=0
for a in "$@"; do
  case "$a" in --cores) CORES=1 ;; --purge) PURGE=1; CORES=1 ;; *) echo "unknown option $a" >&2; exit 1 ;; esac
done

pkill -f 'python3 -m melon_arcade' 2>/dev/null || true
rm -f /dev/shm/melon-arcade.fb
rm -rf /opt/melon-arcade
rm -f "/data/media/ROMs/Doom/Meloom.wad" "/data/media/ROMs/Doom/Meloom 2.wad"      # made by the installer
echo "removed /opt/melon-arcade"

if [[ $CORES -eq 1 ]]; then
  apt-get remove -y libretro-nestopia libretro-snes9x libretro-genesisplusgx || true
  rm -f /usr/local/lib/libretro/prboom_libretro.so
fi
if [[ $PURGE -eq 1 ]]; then
  read -r -p "Delete your saves AND all games in /data/media/ROMs? [y/N] " ok
  if [[ "${ok,,}" == y ]]; then
    rm -rf /data/arcade /data/media/ROMs
    echo "deleted /data/arcade and /data/media/ROMs"
  fi
else
  # empty ROM folders go (then the USB import stops looking for put_ROMs_here); games and saves stay
  rmdir /data/media/ROMs/NES /data/media/ROMs/SNES /data/media/ROMs/Genesis /data/media/ROMs/Doom /data/media/ROMs 2>/dev/null || true
  echo "kept your games (/data/media/ROMs, if any) and saves (/data/arcade)"
fi
echo "Melon Arcade removed. The pedal needs no restart."
