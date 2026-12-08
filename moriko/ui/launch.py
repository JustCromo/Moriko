"""Avvio dell'app Moriko e apertura dal palco (tasto destro)."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys

from ..errors import MorikoError


def run_panel(cfg: dict) -> int:
    os.environ.setdefault("GSK_RENDERER", "cairo")  # leggera: niente GPU per una finestrella
    try:
        panel = importlib.import_module("moriko.ui.panel")
    except (ImportError, ValueError) as exc:
        raise MorikoError("no_gui", detail=str(exc)) from None
    return panel.run(cfg)


def panel_env(env: dict[str, str]) -> dict[str, str]:
    """L'ambiente per l'app aperta dal palco: senza il preload di layer-shell, che non le serve."""
    new = dict(env)
    preload = [p for p in new.get("LD_PRELOAD", "").split() if "gtk4-layer-shell" not in p]
    if preload:
        new["LD_PRELOAD"] = " ".join(preload)
    else:
        new.pop("LD_PRELOAD", None)
    new.pop("MORIKO_PRELOADED", None)
    return new


def open_panel() -> None:
    """Apre l'app in un processo a parte; se è già aperta, GTK la riporta davanti."""
    subprocess.Popen([sys.executable, "-m", "moriko", "panel"], env=panel_env(dict(os.environ)),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
