#!/usr/bin/env bash
# Melon Arcade: NES / SNES / Genesis games and Doom on the Melon Pedal.
#
#   sudo ./install.sh          # install or update (run it from this folder, on the Pi)
#   sudo ./uninstall.sh        # take it out again (see that script)
#
# What it adds, and nothing else:
#   /opt/melon-arcade/              the arcade program (melon_arcade/) and uninstall.sh
#   /data/media/ROMs/{NES,SNES,Genesis,Doom}   your games (USB stick put_ROMs_here, network share Melon/ROMs)
#   /data/arcade/                   cartridge saves, save states, recently played, volume
#   Debian packages libretro-nestopia, libretro-snes9x, libretro-genesisplusgx (the emulators)
#   Doom: the PrBoom core and Meloom, the Melon version of Freedoom (doom/install-doom.sh)
# melon-pedald offers "Melon Arcade" in the browser's Games tab as soon as /opt/melon-arcade is there
# (no restart needed). For ROM import from a USB stick, run software/system/setup-usb-import.sh again once.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/melon-arcade
ROMS=/data/media/ROMs
DATA=/data/arcade
OWNER="${SUDO_USER:-root}"
GROUP=melon-media

echo "== Emulators (libretro cores) and Python parts"
apt-get install -y libretro-nestopia libretro-snes9x libretro-genesisplusgx python3-numpy python3-pil
apt-get install -y python3-jack-client || echo "(python3-jack-client missing: the games will have no sound)"

echo "== Program -> $DEST"
install -d -m 755 "$DEST"
rm -rf "$DEST/melon_arcade"
cp -r "$HERE/melon_arcade" "$DEST/"
find "$DEST/melon_arcade" -name '__pycache__' -prune -exec rm -rf {} +
install -m 755 "$HERE/uninstall.sh" "$DEST/uninstall.sh"
install -m 644 "$HERE/README.md" "$DEST/README.md"

echo "== Folders"
getent group "$GROUP" >/dev/null || groupadd --system "$GROUP"
[[ "$OWNER" != root ]] && usermod -aG "$GROUP" "$OWNER"
install -d -o root -g "$GROUP" -m 2775 /data/media "$ROMS" "$ROMS/NES" "$ROMS/SNES" "$ROMS/Genesis" "$ROMS/Doom"
install -d -o "$OWNER" -m 755 "$DATA"

echo "== Doom"
DEST="$DEST" ROMS="$ROMS" bash "$HERE/doom/install-doom.sh" \
  || echo "(Doom was not installed, everything else is fine; try again: sudo bash $HERE/doom/install-doom.sh)"

cat <<MSG

Melon Arcade installed.
  On the pedal: hold knob 4 (browser) -> press knob 2 to the Games tab -> Melon Arcade -> press knob 4.
  Doom: Melon Arcade -> DOOM -> Meloom (the guitar is muted while you play)
  Games: copy ROMs to a USB stick folder put_ROMs_here/NES, /SNES or /Genesis and plug it in
         (run  sudo ../system/setup-usb-import.sh  once so the import knows the ROMs folder),
         or copy them to the network share: \\\\melon-pedal\\Melon\\ROMs\\...
  Remove: sudo $DEST/uninstall.sh
MSG
