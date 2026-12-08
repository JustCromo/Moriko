#!/bin/sh
# Removes what install.sh installed. Your spirit (~/.local/share/moriko) and your settings
# (~/.config/moriko) stay, unless you pass --purge.
#
#   ./uninstall.sh           remove the program, keep spirit and settings
#   ./uninstall.sh --purge   also delete the spirit, the album and the settings
set -eu

PREFIX=${MORIKO_PREFIX:-$HOME/.local}
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}
APP=$PREFIX/lib/moriko
BIN=$PREFIX/bin/moriko

purge=0
for arg in "$@"; do
    case $arg in
        --purge) purge=1 ;;
        -h|--help) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) printf 'moriko: unknown option: %s (see --help)\n' "$arg" >&2; exit 2 ;;
    esac
done

removed=0
gone() { printf 'removed %s\n' "$1"; removed=1; }

if [ -f "$APP/.moriko-install" ]; then rm -rf "$APP"; gone "$APP"; fi
if [ -f "$BIN" ] && grep -q "moriko-installer" "$BIN"; then rm -f "$BIN"; gone "$BIN"; fi
for f in "$DATA/applications/io.moriko.Panel.desktop" "$CONFIG/autostart/io.moriko.Stage.desktop"; do
    if [ -f "$f" ] && grep -q "X-Moriko-Installer" "$f"; then rm -f "$f"; gone "$f"; fi
done
for size in 24 48 96 192; do
    f="$DATA/icons/hicolor/${size}x${size}/apps/io.moriko.Panel.png"
    if [ -f "$f" ]; then rm -f "$f"; gone "$f"; fi
done

if [ "$purge" = 1 ]; then
    for d in "$DATA/moriko" "$CONFIG/moriko"; do
        if [ -d "$d" ] && [ ! -L "$d" ]; then rm -rf "$d"; gone "$d"; fi
    done
else
    [ -d "$DATA/moriko" ] && printf 'kept your spirit in %s (--purge deletes it)\n' "$DATA/moriko"
fi
[ "$removed" = 1 ] || printf 'nothing to remove\n'
exit 0
