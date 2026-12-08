#!/bin/sh
# Moriko installer: for the current user only. No root, no network.
#
#   ./install.sh                 install (asks whether to start Moriko at login)
#   ./install.sh --autostart     install and start Moriko at login
#   ./install.sh --no-autostart  install without autostart
#   ./install.sh --check         only check the requirements
#
# Files: code in ~/.local/lib/moriko, command ~/.local/bin/moriko, app menu entry and icon
# in ~/.local/share, autostart in ~/.config/autostart. Your spirit lives in
# ~/.local/share/moriko and is never touched by install or uninstall.
set -eu

SRC=$(cd "$(dirname "$0")" && pwd)
PREFIX=${MORIKO_PREFIX:-$HOME/.local}
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}
APP=$PREFIX/lib/moriko
BIN=$PREFIX/bin/moriko
MARK=".moriko-install"
PY=${PYTHON:-python3}

say() { printf '%s\n' "$*"; }
warn() { printf 'moriko: %s\n' "$*" >&2; }

autostart=ask
check_only=0
for arg in "$@"; do
    case $arg in
        --autostart) autostart=yes ;;
        --no-autostart) autostart=no ;;
        --check) check_only=1 ;;
        -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) warn "unknown option: $arg (see --help)"; exit 2 ;;
    esac
done

# --- requirements -----------------------------------------------------------------

distro_hint() {
    ids=""
    if [ -r /etc/os-release ]; then
        ids=$(. /etc/os-release && printf '%s %s' "${ID:-}" "${ID_LIKE:-}")
    fi
    case " $ids " in
        *" arch "*) say "    sudo pacman -S --needed python python-gobject gtk4 gtk4-layer-shell" ;;
        *" debian "*|*" ubuntu "*)
            say "    sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-gtk4layershell-1.0" ;;
        *" fedora "*|*" rhel "*) say "    sudo dnf install python3 python3-gobject gtk4 gtk4-layer-shell" ;;
        *" suse "*|*" opensuse "*)
            say "    sudo zypper install python3 python3-gobject python3-gobject-Gdk typelib-1_0-Gtk-4_0 gtk4-layer-shell" ;;
        *) say "    Python 3.11+, PyGObject, GTK 4.10+ and (optional) gtk4-layer-shell from your distribution" ;;
    esac
}

if ! command -v "$PY" >/dev/null 2>&1; then
    warn "python3 not found. Install it with your package manager:"
    distro_hint
    exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    warn "Python 3.11 or newer is needed (found $("$PY" -c 'import platform; print(platform.python_version())'))."
    exit 1
fi

GUI_CHECK='
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
v = (Gtk.get_major_version(), Gtk.get_minor_version())
if v < (4, 10):
    raise SystemExit(f"GTK {v[0]}.{v[1]} found, 4.10+ needed")
print(f"GTK {v[0]}.{v[1]}")
'
gui=ok
gui_detail=$("$PY" -c "$GUI_CHECK" 2>&1) || gui=missing
layer=ok
"$PY" - <<'EOF' >/dev/null 2>&1 || layer=missing
import ctypes.util, gi
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk4LayerShell
assert ctypes.util.find_library("gtk4-layer-shell")
EOF

say "Python:      ok ($("$PY" -c 'import platform; print(platform.python_version())'))"
if [ "$gui" = ok ]; then
    say "GTK 4:       ok ($gui_detail)"
else
    say "GTK 4:       missing - the app and the desktop spirit need it (${gui_detail##*: })"
fi
if [ "$layer" = ok ]; then
    say "layer-shell: ok (Moriko walks in a strip above the dock)"
else
    say "layer-shell: missing - optional: without it Moriko uses X11/XWayland to live on the desktop"
fi
if [ "$gui" != ok ] || [ "$layer" != ok ]; then
    say "To install what is missing (needs your password, run it yourself):"
    distro_hint
fi
if [ "$check_only" = 1 ]; then
    [ "$gui" = ok ] && exit 0 || exit 1
fi

# --- files ------------------------------------------------------------------------

[ -f "$SRC/moriko/__init__.py" ] && [ -f "$SRC/assets/sprites/sprites.json" ] || {
    warn "run this script from the Moriko folder (moriko/ and assets/ not found)"; exit 1; }

if [ -e "$APP" ] && [ ! -f "$APP/$MARK" ]; then
    warn "$APP exists and was not made by this installer: not touching it"
    exit 1
fi
if [ -e "$BIN" ] && ! grep -q "moriko-installer" "$BIN" 2>/dev/null; then
    warn "$BIN exists and was not made by this installer: not touching it"
    exit 1
fi

rm -rf "$APP"
mkdir -p "$APP/assets" "$PREFIX/bin"
cp -R "$SRC/moriko" "$APP/moriko"
cp -R "$SRC/assets/sprites" "$APP/assets/sprites"
cp -R "$SRC/assets/icon" "$APP/assets/icon"
rm -rf "$APP/assets/sprites/tools"
find "$APP" -name __pycache__ -type d -prune -exec rm -rf {} +
printf 'installed from %s\n' "$SRC" > "$APP/$MARK"

# The command: runs the installed copy with the system Python (which has GTK)
{
    printf '#!/bin/sh\n# moriko-installer: launcher for the installed copy\n'
    printf 'APP=%s\n' "'$(printf '%s' "$APP" | sed "s/'/'\\\\''/g")'"
    printf 'PYTHONPATH="$APP${PYTHONPATH:+:$PYTHONPATH}" exec %s -m moriko "$@"\n' \
        "'$(command -v "$PY" | sed "s/'/'\\\\''/g")'"
} > "$BIN"
chmod 755 "$BIN"

# Desktop entries need double quotes around paths with spaces
exec_bin=$(printf '%s' "$BIN" | sed 's/\\/\\\\/g; s/"/\\"/g; s/`/\\`/g; s/\$/\\$/g')
mkdir -p "$DATA/applications"
cat > "$DATA/applications/io.moriko.Panel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Moriko
GenericName=Desktop spirit
GenericName[it]=Spiritello del desktop
Comment=A little forest spirit to look after
Comment[it]=Uno spiritello del bosco da accudire
Exec="$exec_bin" panel
Icon=io.moriko.Panel
Terminal=false
Categories=Game;Simulation;
Keywords=tamagotchi;pet;spirit;forest;
StartupWMClass=io.moriko.Panel
Actions=stage;
X-Moriko-Installer=1

[Desktop Action stage]
Name=Show Moriko on the desktop
Name[it]=Mostra Moriko sul desktop
Exec="$exec_bin" stage
EOF
for size in 24 48 96 192; do
    dir="$DATA/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    cp "$SRC/assets/icon/moriko-$size.png" "$dir/io.moriko.Panel.png"
done
command -v update-desktop-database >/dev/null 2>&1 \
    && update-desktop-database -q "$DATA/applications" 2>/dev/null || true
command -v gtk-update-icon-cache >/dev/null 2>&1 \
    && gtk-update-icon-cache -q -t "$DATA/icons/hicolor" 2>/dev/null || true

# --- autostart --------------------------------------------------------------------

if [ "$autostart" = ask ]; then
    if [ -t 0 ]; then
        printf 'Start Moriko on the desktop at every login? [Y/n] '
        read -r answer || answer=""
        case $answer in [nN]*) autostart=no ;; *) autostart=yes ;; esac
    else
        autostart=no
    fi
fi
auto="$CONFIG/autostart/io.moriko.Stage.desktop"
if [ "$autostart" = yes ]; then
    mkdir -p "$CONFIG/autostart"
    cat > "$auto" <<EOF
[Desktop Entry]
Type=Application
Name=Moriko
Comment=The forest spirit on your desktop
Exec="$exec_bin" stage
Icon=io.moriko.Panel
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
X-Moriko-Installer=1
EOF
elif [ -f "$auto" ] && grep -q "X-Moriko-Installer" "$auto"; then
    rm -f "$auto"
fi

# --- done -------------------------------------------------------------------------

say ""
say "Moriko is installed."
case ":$PATH:" in
    *":$PREFIX/bin:"*) ;;
    *) say "Note: $PREFIX/bin is not in your PATH; use $BIN or add it to PATH." ;;
esac
if [ "$autostart" = yes ]; then
    case "${XDG_CURRENT_DESKTOP:-}" in
        *Hyprland*|*sway*|*niri*|*river*|*wlroots*)
            say "Note: your compositor may ignore ~/.config/autostart; if Moriko does not start,"
            say "add this command to its startup list: \"$BIN\" stage" ;;
    esac
fi
say "Start:  moriko stage     (the spirit on the desktop; right click on it opens the app)"
say "        moriko panel     (the app, also in your applications menu)"
say "        moriko egg       (if you have no spirit yet: a new egg)"
