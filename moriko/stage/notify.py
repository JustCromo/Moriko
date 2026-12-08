"""Notifiche del desktop: quando ha fame, è sporco, è malato o si è evoluto.

Le manda Moriko sul desktop (il palco), l'unico processo sempre acceso. Lo standard è
org.freedesktop.Notifications su D-Bus: lo capiscono GNOME, KDE, XFCE, mako, dunst, swaync…
Cliccando la notifica si apre l'app. Mai durante le ore di silenzio né mentre dorme; lo
stesso avviso al massimo ogni `repeat_hours`.
"""

from __future__ import annotations

from typing import Callable

from .. import lines as lines_mod
from ..config import hhmm_minutes

ALERTS = ("sick", "hungry", "dirty", "poop", "sad", "tired", "goodbye")
EVENTS = ("evolved", "hatched", "left")


def in_quiet_hours(minute_of_day: int, start: str, end: str) -> bool:
    """True se l'ora (minuti dalla mezzanotte) cade tra start ed end (anche a cavallo
    della mezzanotte). start == end: nessun silenzio."""
    a, b = hhmm_minutes(start), hhmm_minutes(end)
    if a == b:
        return False
    if a < b:
        return a <= minute_of_day < b
    return minute_of_day >= a or minute_of_day < b


class Planner:
    """Decide quali notifiche mandare a ogni nuovo stato. Logica pura, senza D-Bus."""

    def __init__(self, repeat_seconds: float) -> None:
        self.repeat = repeat_seconds
        self.sent: dict[str, float] = {}
        self.shown: set[str] = set()           # avvisi già notificati e ancora attivi
        self.last_event: int | None = None

    def update(self, status: dict, now: float, quiet: bool) -> list[tuple[str, str]]:
        """[(tipo, dettaglio)] da notificare: ("alert", "hungry"), ("event", "evolved:…")."""
        out: list[tuple[str, str]] = []
        events = status.get("events") or []
        newest = max((e["id"] for e in events), default=0)
        if self.last_event is None or newest < self.last_event:
            self.last_event = newest           # all'avvio (o spiritello nuovo) niente arretrati
        fresh = [e for e in events if e["id"] > self.last_event]
        self.last_event = max(self.last_event, newest)
        alerts = set(status.get("alerts") or [])
        self.shown &= alerts                   # un avviso risolto si potrà rinotificare
        if quiet or status.get("asleep"):
            return out
        for e in sorted(fresh, key=lambda e: e["id"]):
            if e["type"] in EVENTS:
                out.append(("event", f"{e['type']}:{e.get('detail', '')}"))
        for a in ALERTS:
            if a in alerts and a not in self.shown \
                    and now - self.sent.get(a, float("-inf")) >= self.repeat:
                self.sent[a] = now
                self.shown.add(a)
                out.append(("alert", a))
        return out


def message(kind: str, detail: str, status: dict, t) -> str:
    """Il testo di una notifica, nella lingua scelta."""
    name = t(f"form.{status.get('form') or lines_mod.LINES[lines_mod.DEFAULT_LINE].baby}")
    if kind == "alert":
        return f"{name} {t('alert.' + detail)}"
    etype, _, edetail = detail.partition(":")
    if etype == "evolved" and "_" in edetail:
        old, _, new = edetail.partition("_")
        return t("news.evolved", old=t(f"form.{old}"), new=t(f"form.{new}"))
    if etype == "evolved":
        return t("notify.matured", name=name)
    if etype == "hatched":
        return t("notify.hatched", name=name)
    return t("notify.left", name=name)


class Sender:
    """Manda le notifiche sul bus di sessione; on_click() quando se ne clicca una."""

    def __init__(self, icon: str, on_click: Callable[[], None]) -> None:
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.icon = icon
        self.on_click = on_click
        self.ids: set[int] = set()
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            self.bus = None
            return
        self.bus.signal_subscribe("org.freedesktop.Notifications",
                                  "org.freedesktop.Notifications", "ActionInvoked",
                                  "/org/freedesktop/Notifications", None,
                                  Gio.DBusSignalFlags.NONE, self._on_action)

    def _on_action(self, _conn, _sender, _path, _iface, _signal, params) -> None:
        nid, _action = params.unpack()
        if nid in self.ids:
            self.ids.discard(nid)
            self.on_click()

    def send(self, title: str, body: str, open_label: str) -> None:
        if self.bus is None:
            return
        GLib = self.GLib
        hints = {"desktop-entry": GLib.Variant("s", "io.moriko.Panel"),
                 "category": GLib.Variant("s", "im")}
        args = GLib.Variant("(susssasa{sv}i)", ("Moriko", 0, self.icon, title, body,
                                                ["default", open_label], hints, -1))

        def done(bus, res):
            try:
                self.ids.add(bus.call_finish(res).unpack()[0])
            except GLib.Error:
                pass
        self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify", args, GLib.VariantType("(u)"),
                      self.Gio.DBusCallFlags.NONE, 2000, None, done)
