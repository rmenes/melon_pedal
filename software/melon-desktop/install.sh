#!/usr/bin/env bash
# Melon Desktop: a small desktop for a monitor on the pedal's HDMI port, started from the pedal's menu.
#
#   sudo ./install.sh          # install or update (run it from this folder, on the Pi)
#   sudo ./uninstall.sh        # take it out again
#
# What it adds, and nothing else:
#   /opt/melon-desktop/                              its settings, start script and uninstall.sh
#   /etc/systemd/system/melon-desktop.service        never starts by itself, only from the pedal's menu
#   /etc/polkit-1/rules.d/50-melon-desktop.rules     lets the pedal's controller start and stop that service
#   Debian packages: labwc (window manager), waybar, swaybg, seatd, foot, pcmanfm, chromium
# melon-pedald shows the HDMI tab in the browser as soon as the service is there (no restart needed).
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/melon-desktop
RUN_USER="${SUDO_USER:-}"
[[ -n "$RUN_USER" && "$RUN_USER" != root ]] || { echo "Run with sudo from the pedal's user." >&2; exit 1; }

if grep -q ' overlay / ' /proc/mounts || grep -q 'boot=overlay' /proc/cmdline; then
  echo "The system is read-only: the desktop would be gone after a restart. First:" >&2
  echo "  sudo ../system/setup-readonly.sh disable && sudo reboot      (and 'enable' again afterwards)" >&2
  exit 1
fi

echo "== Packages"
PKGS=(labwc waybar swaybg seatd foot pcmanfm chromium dbus-daemon polkitd adwaita-icon-theme fonts-dejavu-core)
apt-get update
apt-cache show chromium-sandbox >/dev/null 2>&1 && PKGS+=(chromium-sandbox)
# a desktop sound server would take the audio interface away from JACK: never install one along the way
plan="$(apt-get install -s --no-install-recommends "${PKGS[@]}")"
if grep -qE '^Inst (pipewire|pipewire-pulse|wireplumber|pulseaudio) ' <<<"$plan"; then
  echo "These packages would bring a sound server (PipeWire / PulseAudio) that can take the audio interface" >&2
  echo "away from the pedal. Nothing was installed." >&2
  exit 1
fi
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${PKGS[@]}"

echo "== Files -> $DEST"
systemctl stop melon-desktop.service 2>/dev/null || true
rm -rf "$DEST"
install -d -m 755 "$DEST"
cp -r "$HERE/bin" "$HERE/config" "$HERE/uninstall.sh" "$HERE/README.md" "$DEST/"
chmod -R u=rwX,go=rX "$DEST"
chmod 755 "$DEST"/bin/* "$DEST/uninstall.sh"       # a copy from Windows loses the executable bit

echo "== Service"
sed "s/__USER__/$RUN_USER/" "$HERE/melon-desktop.service" > /etc/systemd/system/melon-desktop.service
install -d /etc/polkit-1/rules.d
cat > /etc/polkit-1/rules.d/50-melon-desktop.rules <<RULES
// Melon Pedal: the controller ($RUN_USER) may start and stop the HDMI desktop from the pedal's menu
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" &&
        action.lookup("unit") == "melon-desktop.service" &&
        (action.lookup("verb") == "start" || action.lookup("verb") == "stop") &&
        subject.user == "$RUN_USER") {
        return polkit.Result.YES;
    }
});
RULES
chmod 644 /etc/polkit-1/rules.d/50-melon-desktop.rules
systemctl daemon-reload
systemctl enable --now seatd.service

cat <<MSG

Melon Desktop installed.
  Plug a monitor (and a USB keyboard and mouse) into the pedal, then on the pedal:
  hold knob 4 (browser) -> press knob 2 to the HDMI tab -> press knob 4 = start. The same again stops it.
  Remove: sudo $DEST/uninstall.sh
MSG
