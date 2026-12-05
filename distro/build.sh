#!/usr/bin/env bash
# Builds the Melon StudioFX live ISO (x86_64): Debian 13 + real-time kernel + JACK + mod-host
# + Melon Plugins (LV2) + the Melon Pedal software (melon-pedald, melon-display, melon-ble).
#
#   sudo distro/build.sh Melon-Plugins-v1.2.4-Linux.zip
#
# Runs as root on Debian 13 "trixie" (or a trixie container started with --privileged) with
#   apt-get install live-build debootstrap unzip file curl xorriso squashfs-tools
# The GitHub workflow .github/workflows/studiofx-iso.yml does all of this; see distro/README.md.
#
# Env: WORK (default distro/work), OUT (default distro/out), EXCLUDE (plugin names to leave out, e.g. "Rack"),
#      PEDAL_COMMIT (shown in /etc/melon-studiofx-release; default: git HEAD)
set -euo pipefail

die() { echo "build.sh: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run as root (live-build needs it)"
[ $# -ge 1 ] && [ -f "$1" ] || die "usage: build.sh Melon-Plugins-<version>-Linux.zip"
command -v lb >/dev/null || die "live-build is not installed (apt-get install live-build)"

ZIP="$(realpath "$1")"
HERE="$(cd "$(dirname "$0")" && pwd)"
SW="$HERE/../software"
WORK="${WORK:-$HERE/work}"
OUT="${OUT:-$HERE/out}"
EXCLUDE="${EXCLUDE:-}"
PLUGINS_VERSION="$(basename "$ZIP" .zip | sed -e 's/^Melon-Plugins-//' -e 's/-Linux$//')"
PEDAL_COMMIT="${PEDAL_COMMIT:-$(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || echo unknown)}"
VERSION="${STUDIOFX_VERSION:-$(date +%Y%m%d)-${PEDAL_COMMIT:0:7}}"

echo "== Melon StudioFX $VERSION (plugins $PLUGINS_VERSION, pedal $PEDAL_COMMIT)"
rm -rf "$WORK"
mkdir -p "$WORK" "$OUT"
cp -a "$HERE/auto" "$HERE/config" "$WORK/"
chmod +x "$WORK"/auto/* "$WORK"/config/hooks/normal/*
INC="$WORK/config/includes.chroot"

echo "== Melon Plugins (LV2, x86_64) -> /usr/lib/lv2"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
unzip -q "$ZIP" -d "$TMP"
compgen -G "$TMP/*/LV2/*.lv2" >/dev/null || die "$ZIP has no LV2 folder"
file "$TMP"/*/LV2/*.lv2/*.so | grep -q "x86-64" || die "$ZIP has no x86_64 binaries (use the -Linux.zip, not -Linux-arm64.zip)"
mkdir -p "$INC/usr/lib/lv2"
for b in "$TMP"/*/LV2/*.lv2; do
    n="$(basename "$b" .lv2)"
    for t in $EXCLUDE; do [ "$n" = "Melon $t" ] && { echo "   skipped $n (EXCLUDE)"; continue 2; }; done
    cp -a "$b" "$INC/usr/lib/lv2/"
    echo "   $n"
done

echo "== pedal software"
install -d "$INC/opt/melon-pedald" "$INC/opt/melon-display" "$INC/opt/melon-ble"
cp -a "$SW/melon-pedald/melon_pedald" "$INC/opt/melon-pedald/"
cp -a "$SW/melon-display/melon_display" "$INC/opt/melon-display/"
install -m 755 "$SW/melon-ble/melon_ble.py" "$SW/melon-ble/melon_remote_cli.py" "$INC/opt/melon-ble/"

install -d "$INC/usr/local/lib/melon-pedal"
install -m 755 "$SW/system/start-jack.sh" "$SW/system/cpu-performance.sh" "$INC/usr/local/lib/melon-pedal/"
install -m 755 "$SW/system/melon-audio.py" "$INC/usr/local/lib/melon-pedal/melon-audio"
install -d "$INC/etc/melon-pedal/audio.d" "$INC/etc/udev/rules.d"
cp "$SW"/system/audio.d/*.conf "$INC/etc/melon-pedal/audio.d/"
install -m 644 "$SW/system/90-melon-audio.rules" "$INC/etc/udev/rules.d/"
install -m 644 "$SW/system/melon-pedal.default" "$INC/etc/default/melon-pedal"

# unit templates (__USER__ etc.); hook 0500 fills them in and enables them
U="$INC/usr/share/melon-studiofx/units"
install -d "$U"
cp "$SW"/system/melon-{jack,modhost,pedald}.service "$SW/system/melon-pedal.target" \
   "$SW/melon-display/melon-display.service" "$SW/melon-ble/melon-ble.service" "$U/"

echo "== fonts for the pedal screen (Fredoka, Barlow Semi Condensed; OFL)"
FONTS="$INC/opt/melon-display/melon_display/fonts"
mkdir -p "$FONTS"
GF=https://raw.githubusercontent.com/google/fonts/main/ofl
get() { curl -fsSL "$1" -o "$FONTS/$2" || { rm -f "$FONTS/$2"; echo "   could not download $2 (DejaVu will be used)"; }; }
get "$GF/fredoka/Fredoka%5Bwdth%2Cwght%5D.ttf" Fredoka-Variable.ttf
for w in Medium SemiBold Bold; do get "$GF/barlowsemicondensed/BarlowSemiCondensed-$w.ttf" "BarlowSemiCondensed-$w.ttf"; done

find "$INC" -name __pycache__ -prune -exec rm -rf {} +
cat > "$INC/etc/melon-studiofx-release" <<REL
STUDIOFX_VERSION=$VERSION
MELON_PLUGINS=$PLUGINS_VERSION
MELON_PEDAL_COMMIT=$PEDAL_COMMIT
REL

echo "== live-build (takes 20-40 minutes)"
cd "$WORK"
lb config
lb build 2>&1 | tee build.log
ISO="$(ls -1 ./*.iso 2>/dev/null | head -1)"
[ -n "$ISO" ] || die "no ISO produced, see $WORK/build.log"
NAME="melon-studiofx-$VERSION-amd64.iso"
mv "$ISO" "$OUT/$NAME"
(cd "$OUT" && sha256sum "$NAME" > "$NAME.sha256")
echo "== done: $OUT/$NAME ($(du -h "$OUT/$NAME" | cut -f1))"
