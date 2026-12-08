"""Reazioni al computer: musica in riproduzione e finestre a schermo intero.

- Musica: MPRIS è lo standard con cui i lettori (Spotify, Firefox, mpv…) dicono cosa
  suonano; si legge dal bus D-Bus di sessione, in modo asincrono (il palco non si blocca).
- Schermo intero: su Hyprland si chiede al compositor, dal suo socket, se l'area di lavoro
  visibile sullo schermo del palco ha una finestra a schermo intero. Altrove: niente.

Solo lettura, niente root e niente rete. Qualsiasi errore vale come "niente da segnalare".
"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Callable

MPRIS_PREFIX = "org.mpris.MediaPlayer2."
MAX_PLAYERS = 16
HYPR_TIMEOUT = 0.2          # secondi: il compositor risponde in pochi millisecondi
MAX_REPLY = 1 << 20


def any_playing(statuses) -> bool:
    return any(s == "Playing" for s in statuses)


def hypr_socket(env=os.environ) -> Path | None:
    """Il socket dei comandi di Hyprland, o None se non siamo su Hyprland."""
    sig = env.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    if not sig or "/" in sig or sig.startswith(".") or len(sig) > 200:
        return None
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "hypr" / sig / ".socket.sock"


def hypr_query(path: Path, command: str, timeout: float = HYPR_TIMEOUT) -> bytes | None:
    """Manda un comando (es. "j/monitors") e legge la risposta; None se non risponde."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(path))
            sock.sendall(command.encode())
            data = b""
            while len(data) <= MAX_REPLY:
                chunk = sock.recv(65536)
                if not chunk:
                    return data
                data += chunk
            return None                      # risposta troppo grande: la si ignora
    except OSError:
        return None


def fullscreen_on(monitors, workspaces, monitor_name: str = "") -> bool:
    """True se sullo schermo indicato (vuoto = quello attivo) si vede una finestra a schermo
    intero. Accetta i JSON di `hyprctl monitors -j` e `hyprctl workspaces -j`."""
    if not isinstance(monitors, list) or not isinstance(workspaces, list):
        return False
    mons = [m for m in monitors if isinstance(m, dict)]
    mon = next((m for m in mons if m.get("name") == monitor_name), None) if monitor_name else None
    if mon is None:
        mon = next((m for m in mons if m.get("focused") is True), None)
    if mon is None:
        return False
    ids = set()
    for key in ("activeWorkspace", "specialWorkspace"):
        ws = mon.get(key)
        if isinstance(ws, dict) and isinstance(ws.get("id"), int) and ws["id"] != 0:
            ids.add(ws["id"])
    return any(isinstance(w, dict) and w.get("id") in ids and w.get("hasfullscreen") is True
               for w in workspaces)


def hypr_fullscreen(path: Path, monitor_name: str = "") -> bool | None:
    mons, wss = hypr_query(path, "j/monitors"), hypr_query(path, "j/workspaces")
    if mons is None or wss is None:
        return None
    try:
        return fullscreen_on(json.loads(mons), json.loads(wss), monitor_name)
    except (ValueError, UnicodeDecodeError):
        return None


class MusicWatcher:
    """Chiede a ogni lettore MPRIS se sta suonando; chiama on_change(bool) quando cambia."""

    def __init__(self, on_change: Callable[[bool], None]) -> None:
        from gi.repository import Gio, GLib
        self._Gio, self._GLib = Gio, GLib
        self.on_change = on_change
        self.playing = False
        self._gen = 0
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            self.bus = None

    def _set(self, playing: bool) -> None:
        if playing != self.playing:
            self.playing = playing
            self.on_change(playing)

    def poll(self) -> bool:
        if self.bus is None:
            return False
        self._gen += 1
        gen = self._gen
        GLib = self._GLib
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                      "ListNames", None, GLib.VariantType("(as)"),
                      self._Gio.DBusCallFlags.NONE, 500, None,
                      lambda bus, res: self._on_names(bus, res, gen))
        return True

    def _on_names(self, bus, res, gen: int) -> None:
        try:
            names = bus.call_finish(res).unpack()[0]
        except self._GLib.Error:
            return
        players = [n for n in names if n.startswith(MPRIS_PREFIX)][:MAX_PLAYERS]
        if not players:
            self._set(False)
            return
        answers: list[str] = []
        left = [len(players)]
        GLib = self._GLib

        def done(bus, res):
            try:
                answers.append(str(bus.call_finish(res).unpack()[0]))
            except (GLib.Error, IndexError, TypeError):
                pass
            left[0] -= 1
            if left[0] == 0 and gen == self._gen:
                self._set(any_playing(answers))

        for name in players:
            bus.call(name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "Get",
                     GLib.Variant("(ss)", ("org.mpris.MediaPlayer2.Player", "PlaybackStatus")),
                     GLib.VariantType("(v)"), self._Gio.DBusCallFlags.NONE, 500, None, done)
