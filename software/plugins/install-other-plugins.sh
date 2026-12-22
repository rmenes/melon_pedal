#!/usr/bin/env bash
# Installs the third-party LV2 plugins (Guitarix, GxPlugins, TooB, TAP, Poly, Infamous, mda, ...) to ~/.lv2 on the Pi,
# where melon-pedald finds them and groups them by family (docs/plugin-families.md).
#
#   ./install-other-plugins.sh                 # from the repo's other_lv2/ folder (next to software/)
#   ./install-other-plugins.sh ~/other_lv2     # from a copied folder
#   ./install-other-plugins.sh --list          # what is installed / missing
#   ./install-other-plugins.sh --toob FILE.deb [folder]    # ToobAmp from a downloaded package (Pi without internet)
#
# ToobAmp (28 MB) is not in other_lv2/: its official arm64 package is downloaded from GitHub and checked. Only the
# plugins are taken from it (no desktop window). Its cab and reverb impulses and its ML amp models are copied to the
# pedal's library, where the file browser finds them: IR/TooB Cab, IR/TooB Reverb and ML.
#
# The bundles are prebuilt for arm64. Some Guitarix plugins need two shared libraries from Debian:
# libzita-resampler1 and libfftw3-single3 (installed here when missing). The mda synths (JX10, DX10, ePiano, Piano)
# are Debian's package mda-lv2, installed here too (to /usr/lib/lv2, where the pedal also looks).
# Env: LV2_DEST (default ~/.lv2), MELON_MEDIA_DIR (default /data/media), SKIP_TOOB=1 (leave ToobAmp out)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${LV2_DEST:-$HOME/.lv2}"
LIST=0
[ "${1:-}" = "--list" ] && { LIST=1; shift; }

TOOB_VERSION=1.2.75
TOOB_SHA256=1fac63ff90f0773b8f759f51c42030017f6ab7ed72b6dfc5ae15bb96e4807692
TOOB_URL="https://github.com/rerdavies/ToobAmp/releases/download/v$TOOB_VERSION/toobamp_${TOOB_VERSION}_arm64.deb"
TOOB_DEB=""
if [ "${1:-}" = "--toob" ]; then
    TOOB_DEB="${2:?--toob needs the .deb file}"
    [ -f "$TOOB_DEB" ] || { echo "error: no file $TOOB_DEB" >&2; exit 1; }
    shift 2
fi
MEDIA="${MELON_MEDIA_DIR:-/data/media}"
SRC="${1:-$HERE/../../other_lv2}"
[ -d "$SRC" ] || { echo "error: no plugin folder at $SRC (copy other_lv2 to the Pi and give its path)" >&2; exit 1; }
SRC="$(cd "$SRC" && pwd)"

if [ "$LIST" = 1 ]; then
    for b in "$SRC"/*.lv2; do
        n="$(basename "$b")"
        if [ -f "$DEST/$n/manifest.ttl" ]; then s="installed"; else s="MISSING"; fi
        printf "%-28s %s\n" "$n" "$s"
    done
    if [ -f "$DEST/ToobAmp.lv2/manifest.ttl" ]; then s="installed"; else s="MISSING"; fi
    printf "%-28s %s\n" "ToobAmp.lv2" "$s"
    if [ -f /usr/lib/lv2/mda.lv2/manifest.ttl ]; then s="installed"; else s="MISSING"; fi
    printf "%-28s %s\n" "mda.lv2 (mda-lv2)" "$s"
    exit 0
fi

# shared libraries the Guitarix bundles link to, and the mda synths
need=""
for pkg in libzita-resampler1 libfftw3-single3 mda-lv2; do
    dpkg -s "$pkg" >/dev/null 2>&1 || need="$need $pkg"
done
if [ -n "$need" ]; then
    echo "installing:$need"
    sudo apt-get install -y $need
fi

mkdir -p "$DEST"
n=0
for b in "$SRC"/*.lv2; do
    so="$(ls "$b"/*.so 2>/dev/null | head -1 || true)"
    if [ -n "$so" ] && ! file "$so" | grep -q aarch64; then
        echo "skipped $(basename "$b") (not an arm64 build)"; continue
    fi
    rm -rf "$DEST/$(basename "$b")"
    cp -r "$b" "$DEST/"
    n=$((n + 1))
done
echo "installed $n bundles to $DEST"

media() {    # <files from> <folder in the library>: new files only
    mkdir -p "$MEDIA/$2" 2>/dev/null && cp -n "$1"/*."$3" "$MEDIA/$2/" 2>/dev/null \
        || echo "WARNING: could not copy files to $MEDIA/$2"
}

install_toob() {
    local tmp deb b
    tmp="$(mktemp -d)"
    deb="$TOOB_DEB"
    if [ -z "$deb" ]; then
        deb="$tmp/toobamp.deb"
        echo "downloading ToobAmp $TOOB_VERSION (14 MB)"
        if ! curl -fsSL --retry 3 -o "$deb" "$TOOB_URL"; then
            echo "WARNING: ToobAmp could not be downloaded. The other plugins are installed; run this again with internet."
            rm -rf "$tmp"; return 0
        fi
    fi
    if ! echo "$TOOB_SHA256  $deb" | sha256sum -c --status; then
        echo "WARNING: this is not the expected ToobAmp $TOOB_VERSION package: not installed"
        rm -rf "$tmp"; return 0
    fi
    dpkg-deb -x "$deb" "$tmp/x"
    b="$tmp/x/usr/lib/lv2/ToobAmp.lv2"
    media "$b/impulseFiles/CabIR" "IR/TooB Cab" wav
    media "$b/impulseFiles/reverb" "IR/TooB Reverb" wav
    media "$b/models/tones" "ML" json
    rm -rf "$b/ToobAmpUI.so" "$b/resources" "$DEST/ToobAmp.lv2"
    cp -r "$b" "$DEST/"
    rm -rf "$tmp"
    echo "installed ToobAmp $TOOB_VERSION to $DEST"
}
[ "${SKIP_TOOB:-0}" = 1 ] || install_toob

# a plugin whose library can't load would fail in mod-host: report missing libraries now
missing="$(for so in "$DEST"/*.lv2/*.so; do ldd "$so" 2>/dev/null | grep 'not found' | sed "s#^#$(basename "$(dirname "$so")"): #"; done \
           | grep -v '_gui.so\|X11\|cairo' || true)"
[ -z "$missing" ] || { echo "WARNING, missing libraries:"; echo "$missing"; }

echo "Restart mod-host so it loads the new plugins (the controller restarts with it):  sudo systemctl restart melon-modhost"
