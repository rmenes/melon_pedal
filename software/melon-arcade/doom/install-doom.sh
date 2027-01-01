#!/usr/bin/env bash
# Doom for Melon Arcade: the PrBoom core and Meloom, Freedoom with Melon pictures. Called by ../install.sh;
# can be run again on its own. Needs the internet and about 200 MB while it works.
#
#   sudo ./install-doom.sh
#
# What it adds:
#   /usr/local/lib/libretro/prboom_libretro.so      built here from its source (Debian has no package) + prboom-melon.patch
#   /data/media/ROMs/Doom/Meloom.wad, Meloom 2.wad  Freedoom phase 1 and 2 with Melon pictures (build.py)
#   /opt/melon-arcade/doom/                         this folder, and the licences and names of the people who made them
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST=${DEST:-/opt/melon-arcade}/doom
GAMES=${ROMS:-/data/media/ROMs}/Doom
CORE=${CORE_DIR:-/usr/local/lib/libretro}/prboom_libretro.so
PRBOOM=535b8315e42f22887f36715de3ffc72b34d2dad5        # libretro-prboom, 2026-03-31
FREEDOOM=0.13.0
FREEDOOM_SHA=3f9b264f3e3ce503b4fb7f6bdcb1f419d93c7b546f4df3e874dd878db9688f59

WORK=$(mktemp -d /var/tmp/melon-doom.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
quietly=(nice -n 10)                                    # leave the audio cores (2-3) alone while the pedal plays
[[ $(nproc) -ge 4 ]] && quietly+=(taskset -c 0,1)

mkdir -p "$DEST/freedoom" "$DEST/prboom" "$(dirname "$CORE")"
if [[ "$HERE" != "$DEST" ]]; then
  install -m 644 "$HERE"/{build,art,wad}.py "$HERE/prboom-melon.patch" "$DEST/"
  install -m 755 "$HERE/install-doom.sh" "$DEST/"
fi

STAMP="$PRBOOM $(sha256sum < "$HERE/prboom-melon.patch" | cut -d' ' -f1)"
if [[ -s "$CORE" && "$(cat "$DEST/prboom/built" 2>/dev/null)" == "$STAMP" ]]; then
  echo "   PrBoom: already there"
else
  echo "   PrBoom: building (about a minute or two on a Pi 4)"
  command -v git >/dev/null && command -v make >/dev/null && command -v cc >/dev/null \
    || apt-get install -y git make gcc libc6-dev
  git init -q "$WORK/prboom"
  git -C "$WORK/prboom" fetch -q --depth 1 https://github.com/libretro/libretro-prboom "$PRBOOM"
  git -C "$WORK/prboom" -c advice.detachedHead=false checkout -q FETCH_HEAD
  git -C "$WORK/prboom" apply "$HERE/prboom-melon.patch"
  "${quietly[@]}" make -C "$WORK/prboom" -j2 > "$WORK/make.log" 2>&1 || { tail -20 "$WORK/make.log" >&2; exit 1; }
  install -m 644 "$WORK/prboom/prboom_libretro.so" "$CORE"
  install -m 644 "$WORK/prboom/COPYING" "$WORK/prboom/AUTHORS" "$DEST/prboom/"
  echo "$STAMP" > "$DEST/prboom/built"
fi

echo "   Freedoom $FREEDOOM: downloading (24 MB)"
curl -fsSL --retry 3 -o "$WORK/freedoom.zip" \
  "https://github.com/freedoom/freedoom/releases/download/v$FREEDOOM/freedoom-$FREEDOOM.zip"
echo "$FREEDOOM_SHA  $WORK/freedoom.zip" | sha256sum -c --quiet
python3 -m zipfile -e "$WORK/freedoom.zip" "$WORK/"
F="$WORK/freedoom-$FREEDOOM"
install -m 644 "$F"/{COPYING,CREDITS,CREDITS-MUSIC}.txt "$DEST/freedoom/"

echo "   Meloom: painting the melons"
"${quietly[@]}" python3 "$HERE/build.py" "$F/freedoom1.wad" "$WORK/Meloom.wad" --phase "PHASE 1"
"${quietly[@]}" python3 "$HERE/build.py" "$F/freedoom2.wad" "$WORK/Meloom 2.wad" --phase "PHASE 2"
mkdir -p "$GAMES"
install -m 664 "$WORK/Meloom.wad" "$WORK/Meloom 2.wad" "$GAMES/"
chgrp melon-media "$GAMES"/Meloom*.wad 2>/dev/null || true
echo "   Doom is ready: Melon Arcade -> DOOM -> Meloom"
