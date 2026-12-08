"""Avvio automatico di Moriko sul desktop all'accesso (standard XDG autostart).

Lo seguono GNOME, KDE, XFCE, Cinnamon, MATE, LXQt, Budgie. Hyprland, Sway e simili di solito
no: lì va aggiunto `moriko stage` all'avvio del compositor. Moriko tocca solo il file che ha
scritto lui (riconoscibile da X-Moriko-Installer).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .errors import MorikoError

FILE_NAME = "io.moriko.Stage.desktop"
MARK = "X-Moriko-Installer=1"
NO_XDG_AUTOSTART = ("Hyprland", "sway", "niri", "river", "wlroots", "i3", "dwl", "labwc")


def path(env=os.environ) -> Path:
    base = env.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(base) / "autostart" / FILE_NAME


def compositor_needs_manual_setup(env=os.environ) -> bool:
    desktops = env.get("XDG_CURRENT_DESKTOP", "").split(":")
    return any(d.lower() == n.lower() for d in desktops for n in NO_XDG_AUTOSTART)


def command() -> str:
    """Il comando per avviare il palco: quello installato, o il lanciatore dei sorgenti."""
    dev = Path(__file__).resolve().parent.parent / "bin" / "moriko"
    found = shutil.which("moriko")
    exe = found or (str(dev) if dev.is_file() else None)
    if exe is None:
        return f'"{sys.executable}" -m moriko stage'
    return '"' + exe.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '" stage'


def is_enabled(env=os.environ) -> bool:
    p = path(env)
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return "Hidden=true" not in text


def set_enabled(on: bool, env=os.environ) -> None:
    p = path(env)
    if p.is_symlink():
        raise MorikoError("unsafe_path", path=str(p))
    if p.exists():
        try:
            mine = MARK in p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            mine = False
        if not mine:
            raise MorikoError("unsafe_path", path=str(p))
    if not on:
        if p.exists():
            p.unlink()
        return
    text = ("[Desktop Entry]\nType=Application\nName=Moriko\n"
            "Comment=The forest spirit on your desktop\n"
            f"Exec={command()}\nIcon=io.moriko.Panel\nTerminal=false\nNoDisplay=true\n"
            f"X-GNOME-Autostart-enabled=true\n{MARK}\n")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
    except OSError as exc:
        raise MorikoError("unsafe_path", path=str(p)) from exc
