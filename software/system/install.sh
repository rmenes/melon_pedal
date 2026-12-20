#!/usr/bin/env bash
# Starts the Melon Pedal at boot: JACK -> mod-host -> controller (+ the display service).
# Run from this folder:  sudo bash install.sh      Re-run after changing these files.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash install.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-}"
[ -n "$RUN_USER" ] && [ "$RUN_USER" != root ] || { echo "Run with sudo from your normal user"; exit 1; }
USER_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
PEDALD_DIR="${PEDALD_DIR:-$USER_HOME/melon-pedald}"

MODHOST="$(command -v mod-host || true)"
[ -n "$MODHOST" ] || { echo "mod-host not found in PATH"; exit 1; }
command -v jackd >/dev/null || { echo "jackd not found (sudo apt install jackd2)"; exit 1; }
python3 -c "import jack, numpy" 2>/dev/null || echo "note: python3-jack-client / python3-numpy missing: no DSP meter, no recorder (sudo apt install python3-jack-client python3-numpy)"
command -v bluetoothctl >/dev/null || echo "note: bluetoothctl missing: no Bluetooth MIDI controllers (sudo apt install bluez)"
[ -d "$PEDALD_DIR/melon_pedald" ] || { echo "controller not found in $PEDALD_DIR (set PEDALD_DIR=...)"; exit 1; }
systemctl list-unit-files melon-display.service >/dev/null 2>&1 || \
    echo "note: melon-display is not installed; the pedal works without the screen"

echo "== user $RUN_USER · controller $PEDALD_DIR · mod-host $MODHOST"
usermod -aG audio "$RUN_USER"

install -d /usr/local/lib/melon-pedal
install -m 755 "$HERE/start-jack.sh" "$HERE/cpu-performance.sh" /usr/local/lib/melon-pedal/
install -m 755 "$HERE/melon-audio.py" /usr/local/lib/melon-pedal/melon-audio
install -d /etc/melon-pedal/audio.d
for f in "$HERE"/audio.d/*.conf; do
    [ -e "/etc/melon-pedal/audio.d/$(basename "$f")" ] || cp "$f" /etc/melon-pedal/audio.d/
done
# the app's choices per interface (buffer size), written by the controller: owned by the pedal's user
install -d -o "$RUN_USER" -m 755 /etc/melon-pedal/user.d
# let the controller restart JACK after a buffer change (app: Audio > Buffer), nothing else
install -d /etc/polkit-1/rules.d
cat > /etc/polkit-1/rules.d/50-melon-pedal.rules <<RULES
// Melon Pedal: the controller ($RUN_USER) may restart melon-jack.service (new buffer size from the app)
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" &&
        action.lookup("unit") == "melon-jack.service" &&
        action.lookup("verb") == "restart" &&
        subject.user == "$RUN_USER") {
        return polkit.Result.YES;
    }
});
RULES
install -m 644 "$HERE/90-melon-audio.rules" /etc/udev/rules.d/
udevadm control --reload
[ -f /etc/default/melon-pedal ] || cp "$HERE/melon-pedal.default" /etc/default/melon-pedal
# keep JACK's shared memory when the last ssh session closes (logind RemoveIPC); active after a reboot
install -d /etc/systemd/logind.conf.d
install -m 644 "$HERE/logind-melon-pedal.conf" /etc/systemd/logind.conf.d/melon-pedal.conf

# melon-mix: output crossfade (seamless presets), scene level trim, clip meter. Optional: the controller works without it.
MIX_UNIT=""
if command -v gcc >/dev/null && [ -f /usr/include/jack/jack.h ]; then
    gcc -O2 -Wall -o /usr/local/bin/melon-mix "$HERE/../melon-mix/melon-mix.c" -ljack -lm -lpthread
    MIX_UNIT=melon-mix
    echo "== melon-mix built"
else
    echo "note: melon-mix not built (sudo apt install gcc libjack-jackd2-dev): presets change with a short gap, no scene level trim, no clip indicator"
fi

# Melon Player (LV2 block that plays a recorded take once / in a loop): built into the user's ~/.lv2
if [ -f "$HERE/../melon-player/melon-player.c" ]; then
    if [ -f /usr/include/lv2/core/lv2.h ] && command -v gcc >/dev/null; then
        sudo -u "$RUN_USER" make -s -C "$HERE/../melon-player" install LV2DIR="$USER_HOME/.lv2" \
            && echo "== Melon Player installed in $USER_HOME/.lv2"
    else
        echo "note: Melon Player not built (sudo apt install gcc make lv2-dev)"
    fi
fi

for u in melon-jack melon-modhost melon-pedald $MIX_UNIT; do
    src="$HERE/$u.service"
    [ "$u" = melon-mix ] && src="$HERE/../melon-mix/melon-mix.service"
    sed -e "s#__USER__#$RUN_USER#" -e "s#__MODHOST__#$MODHOST#" -e "s#__PEDALD_DIR__#$PEDALD_DIR#" \
        "$src" > "/etc/systemd/system/$u.service"
done
cp "$HERE/melon-pedal.target" /etc/systemd/system/

# a re-install: stop the pedal's own services first, so they don't look like processes started by hand
systemctl stop melon-pedal.target melon-pedald.service melon-modhost.service melon-jack.service melon-mix.service 2>/dev/null || true
sleep 1
if pgrep -x jackd >/dev/null || pgrep -x mod-host >/dev/null || pgrep -f "python3 -m melon_pedald" >/dev/null; then
    echo
    echo "jackd / mod-host / melon_pedald are still running by hand. Stop them first:"
    echo "   pkill -f 'python3 -m melon_pedald'; pkill mod-host; pkill jackd"
    echo "then run this installer again."
    systemctl daemon-reload
    exit 1
fi

systemctl daemon-reload
systemctl enable melon-pedal.target melon-jack.service melon-modhost.service melon-pedald.service ${MIX_UNIT:+melon-mix.service}
systemctl restart melon-pedal.target
sleep 6
systemctl --no-pager --lines=0 status melon-jack melon-modhost melon-pedald | grep -E "●|Active:" || true
echo
echo "Logs: journalctl -u melon-pedald -f     Stop: sudo systemctl stop melon-pedal.target"
