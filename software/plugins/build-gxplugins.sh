#!/usr/bin/env bash
# Builds the GxPlugins.lv2 collection (https://github.com/brummer10/GxPlugins.lv2) into LV2 bundles.
# The arm64 result is already in other_lv2/; run this only to update it.
#
#   ./build-gxplugins.sh [output folder]        # default: other_lv2/ at the repo root
#
# On the Pi it builds natively; on a PC it cross-compiles (Debian/Ubuntu: apt install g++-aarch64-linux-gnu lv2-dev).
# Env: CROSS (compiler prefix; CROSS= builds for this machine), GX_REF (commit to build), JOBS
set -euo pipefail

GX_REF="${GX_REF:-19df03e5e1be1a97bf3c60c66a0d3f830c0f35b9}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/../../other_lv2}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
if [ "$(uname -m)" = aarch64 ]; then CROSS="${CROSS-}"; else CROSS="${CROSS-aarch64-linux-gnu-}"; fi
CXX="${CROSS}g++"
# armv8-a runs on every 64-bit Pi, tuned for the Pi 4
if "$CXX" -dumpmachine | grep -q '^aarch64'; then ARCH="-march=armv8-a -mtune=cortex-a72"; else ARCH="-msse3 -mfpmath=sse"; fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git clone -q https://github.com/brummer10/GxPlugins.lv2 "$WORK/gx"
cd "$WORK/gx"
git checkout -q "$GX_REF"
# Slow Gear is left out: the pedal already has the same plugin (same URI) from Guitarix.
git submodule update -q --init --jobs 4 -- $(git config -f .gitmodules --get-regexp 'path$' | awk '{print $2}' | grep -v '^GxSlowGear')

build() {    # one plugin, without its desktop window
    dir="$1"
    name="$(sed -n 's/^[[:space:]]*NAME = \([A-Za-z0-9_]*\).*/\1/p' "$dir/Makefile" | head -1)"
    make -s -C "$dir" nogui CXX="$CXX" STRIP="${CROSS}strip" SSE_CFLAGS="$ARCH" > "$dir/build.log" 2>&1 \
        || { echo "FAILED $dir"; tail -20 "$dir/build.log"; return 1; }
    rm -rf "${OUT:?}/$name.lv2"
    mkdir "$OUT/$name.lv2"
    cp "$dir/$name.so" "$dir"/plugin/*.ttl "$OUT/$name.lv2/"
    echo "built $name.lv2"
}
export -f build
export OUT CXX CROSS ARCH
printf '%s\n' Gx*.lv2 | grep -v '^GxSlowGear' | xargs -P "${JOBS:-$(nproc)}" -I{} bash -c 'build {}'
