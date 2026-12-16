#!/usr/bin/env bash
# Installs the third-party LV2 plugins (Guitarix, TAP, Poly, Infamous, ...) to ~/.lv2 on the Pi,
# where melon-pedald finds them and groups them by family (docs/plugin-families.md).
#
#   ./install-other-plugins.sh                 # from the repo's other_lv2/ folder (next to software/)
#   ./install-other-plugins.sh ~/other_lv2     # from a copied folder
#   ./install-other-plugins.sh --list          # what is installed / missing
#
# The bundles are prebuilt for arm64. Some Guitarix plugins need two shared libraries from Debian:
# libzita-resampler1 and libfftw3-single3 (installed here when missing).
# Env: LV2_DEST (default ~/.lv2)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${LV2_DEST:-$HOME/.lv2}"
LIST=0
[ "${1:-}" = "--list" ] && { LIST=1; shift; }
SRC="${1:-$HERE/../../other_lv2}"
[ -d "$SRC" ] || { echo "error: no plugin folder at $SRC (copy other_lv2 to the Pi and give its path)" >&2; exit 1; }
SRC="$(cd "$SRC" && pwd)"

if [ "$LIST" = 1 ]; then
    for b in "$SRC"/*.lv2; do
        n="$(basename "$b")"
        if [ -f "$DEST/$n/manifest.ttl" ]; then s="installed"; else s="MISSING"; fi
        printf "%-28s %s\n" "$n" "$s"
    done
    exit 0
fi

# shared libraries the Guitarix bundles link to
need=""
for pkg in libzita-resampler1 libfftw3-single3; do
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

# a plugin whose library can't load would fail in mod-host: report missing libraries now
missing="$(for so in "$DEST"/*.lv2/*.so; do ldd "$so" 2>/dev/null | grep 'not found' | sed "s#^#$(basename "$(dirname "$so")"): #"; done \
           | grep -v '_gui.so\|X11\|cairo' || true)"
[ -z "$missing" ] || { echo "WARNING, missing libraries:"; echo "$missing"; }

echo "Restart mod-host so it loads the new plugins (the controller restarts with it):  sudo systemctl restart melon-modhost"
