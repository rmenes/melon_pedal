#!/usr/bin/env bash
# Fetches what the screen program is built from and is not kept in this repository:
#   LVGL (graphics library) and cJSON (only for the simulator), at fixed versions, and the pedal's two fonts,
#   converted to LVGL's format. Needs git, curl, python3 with fonttools (pip install fonttools) and Node (npx).
# Everything lands in folders that git ignores. Run it again after changing a font size below.
set -euo pipefail
cd "$(dirname "$0")/.."
LVGL=v9.2.2 CJSON=v1.7.18

get() { [ -d "$3" ] || git -c advice.detachedHead=false clone -q --depth 1 -b "$2" "$1" "$3"; }
get https://github.com/lvgl/lvgl "$LVGL" firmware/components/lvgl
get https://github.com/DaveGamble/cJSON "$CJSON" sim/cJSON

TTF=tools/ttf; OUT=firmware/components/panel_ui/fonts
mkdir -p "$TTF" "$OUT"
GF=https://raw.githubusercontent.com/google/fonts/main/ofl
dl() { [ -s "$TTF/$2" ] || curl -fsSL --retry 5 --retry-all-errors "$GF/$1" -o "$TTF/$2"; }
dl "fredoka/Fredoka%5Bwdth%2Cwght%5D.ttf" Fredoka-Variable.ttf
dl barlowsemicondensed/BarlowSemiCondensed-SemiBold.ttf BarlowSemiCondensed-SemiBold.ttf
[ -s "$TTF/Fredoka-500.ttf" ] ||
    python3 -m fontTools.varLib.instancer -q "$TTF/Fredoka-Variable.ttf" wght=500 wdth=100 -o "$TTF/Fredoka-500.ttf"

# Latin letters with accents, dashes, quotes, bullet, ellipsis, minus
RANGE=0x20-0x7E,0xA0-0xFF,0x2013,0x2014,0x2018,0x2019,0x201C,0x201D,0x2022,0x2026,0x2212
conv() { # file size name
    [ -s "$OUT/$3.c" ] || npx --yes lv_font_conv@1.5.3 --font "$TTF/$1" -r "$RANGE" --size "$2" --bpp 4 \
        --format lvgl --no-compress --lv-include lvgl.h --lv-font-name "$3" -o "$OUT/$3.c"
}
conv Fredoka-500.ttf 38 fredoka_38
conv Fredoka-500.ttf 28 fredoka_28
conv BarlowSemiCondensed-SemiBold.ttf 38 barlow_38
conv BarlowSemiCondensed-SemiBold.ttf 24 barlow_24
conv BarlowSemiCondensed-SemiBold.ttf 19 barlow_19
echo "ready: LVGL $LVGL, fonts in $OUT"
