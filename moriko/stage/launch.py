"""Avvio del palco.

gtk4-layer-shell deve essere caricata prima di libwayland-client: da Python l'unico modo
affidabile è LD_PRELOAD. Se manca, il processo si rilancia una volta con la variabile
impostata (MORIKO_PRELOADED evita i giri infiniti). Su GNOME e X11 non serve: lì Moriko sta
sul desktop come finestra X11 speciale (vedi x11.py).
"""

from __future__ import annotations

import ctypes.util
import importlib
import os
import sys

from ..errors import MorikoError

LIB_NAME = "gtk4-layer-shell"


def find_layer_shell_lib() -> str | None:
    return ctypes.util.find_library(LIB_NAME)


# Desktop basati su Mutter: niente layer-shell, ma XWayland accetta i widget da desktop X11
MUTTER_DESKTOPS = ("GNOME", "Unity", "Pantheon")


def choose_backend(env: dict[str, str], mode: str, lib: str | None) -> str | None:
    """ "layer" (striscia Wayland), "x11" (X11 o XWayland) o None se non si può."""
    wayland, x11 = bool(env.get("WAYLAND_DISPLAY")), bool(env.get("DISPLAY"))
    if env.get("MORIKO_STAGE_X11") == "1" or mode == "x11":
        return "x11" if x11 else None
    if mode == "layer":
        return "layer" if wayland and lib else None
    mutter = any(d in MUTTER_DESKTOPS for d in env.get("XDG_CURRENT_DESKTOP", "").split(":"))
    if wayland and lib and not mutter:
        return "layer"
    if x11:
        return "x11"
    return "layer" if wayland and lib else None


def preload_env(env: dict[str, str], lib: str | None) -> dict[str, str] | None:
    """L'ambiente con cui rilanciarsi per la striscia, oppure None se non serve."""
    if not lib or env.get("MORIKO_PRELOADED") == "1":
        return None
    current = env.get("LD_PRELOAD", "")
    if LIB_NAME in current:
        return None
    new = dict(env)
    new["LD_PRELOAD"] = f"{lib} {current}".strip()
    new["MORIKO_PRELOADED"] = "1"
    return new


def run(cfg: dict) -> int:
    mode = cfg["stage"]["mode"]
    lib = find_layer_shell_lib()
    backend = choose_backend(dict(os.environ), mode, lib)
    if backend is None:
        raise MorikoError("no_layer_shell" if mode == "layer" else "no_desktop")
    if backend == "layer":
        env = preload_env(dict(os.environ), lib)
        if env is not None:
            os.execve(sys.executable, sys.orig_argv, env)  # non ritorna
    else:
        os.environ["GDK_BACKEND"] = "x11"           # GTK parla con X11 (anche via XWayland)
    # Per poca pixel art il renderer software basta: stessa CPU, circa 135 MB in meno.
    os.environ.setdefault("GSK_RENDERER", "cairo")
    try:
        gtk_stage = importlib.import_module("moriko.stage.gtk_stage")
    except (ImportError, ValueError) as exc:
        raise MorikoError("no_gui", detail=str(exc)) from None
    return gtk_stage.run(cfg, backend)
