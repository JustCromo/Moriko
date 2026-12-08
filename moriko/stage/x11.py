"""Moriko sul desktop con X11 (XFCE, Cinnamon, MATE, i3…) e su GNOME tramite XWayland.

Dove non c'è la striscia layer-shell, il palco è una finestra trasparente senza bordi che il
window manager tratta come parte del desktop, alla maniera dei widget da desktop:
- tipo _NET_WM_WINDOW_TYPE_DESKTOP (sotto le finestre) o _DOCK (sopra), su tutti i desktop
  virtuali, fuori dalla barra delle applicazioni e dal cambio finestra;
- posizione e misura scelte da Moriko: in fondo allo schermo, larga quanto lo schermo;
- i clic passano attraverso tranne sopra Moriko (regione d'input, la imposta GTK).

Si parla con libX11 via ctypes su una connessione propria: le proprietà vivono sul server,
quindi valgono anche per la finestra creata da GTK. Nessuna dipendenza in più.
"""

from __future__ import annotations

import ctypes
import ctypes.util

PROP_MODE_REPLACE = 0
XA_ATOM = 4
XA_CARDINAL = 6
P_POSITION = 1 << 2
P_SIZE = 1 << 3
US_POSITION = 1 << 0
US_SIZE = 1 << 1
P_WIN_GRAVITY = 1 << 9
SOUTH_WEST_GRAVITY = 7
ALL_DESKTOPS = 0xFFFFFFFF


class _SizeHints(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_long), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("min_width", ctypes.c_int), ("min_height", ctypes.c_int),
                ("max_width", ctypes.c_int), ("max_height", ctypes.c_int),
                ("width_inc", ctypes.c_int), ("height_inc", ctypes.c_int),
                ("min_aspect_x", ctypes.c_int), ("min_aspect_y", ctypes.c_int),
                ("max_aspect_x", ctypes.c_int), ("max_aspect_y", ctypes.c_int),
                ("base_width", ctypes.c_int), ("base_height", ctypes.c_int),
                ("win_gravity", ctypes.c_int)]


def window_props(layer: str) -> dict[str, list[str] | int]:
    """Le proprietà EWMH per il livello scelto nelle impostazioni."""
    below = layer in ("bottom", "background")
    return {
        "_NET_WM_WINDOW_TYPE": ["_NET_WM_WINDOW_TYPE_DESKTOP" if below
                                else "_NET_WM_WINDOW_TYPE_DOCK"],
        "_NET_WM_STATE": ["_NET_WM_STATE_BELOW" if below else "_NET_WM_STATE_ABOVE",
                          "_NET_WM_STATE_STICKY", "_NET_WM_STATE_SKIP_TASKBAR",
                          "_NET_WM_STATE_SKIP_PAGER"],
        "_NET_WM_DESKTOP": ALL_DESKTOPS,
    }


def strip_geometry(monitor: tuple[int, int, int, int], height: int,
                   bottom_margin: int) -> tuple[int, int, int, int]:
    """(x, y, larghezza, altezza) della striscia: in fondo al monitor, larga quanto lui."""
    mx, my, mw, mh = monitor
    height = max(1, min(height, mh))
    margin = max(0, min(bottom_margin, mh - height))
    return mx, my + mh - height - margin, max(1, mw), height


class X11:
    """Connessione a X11 per sistemare la finestra del palco. Senza X11 solleva OSError."""

    def __init__(self, display: str | None = None) -> None:
        name = ctypes.util.find_library("X11")
        if not name:
            raise OSError("libX11 not found")
        x = ctypes.CDLL(name)
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XInternAtom.restype = ctypes.c_ulong
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                                      ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_void_p, ctypes.c_int]
        x.XMoveResizeWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        x.XSetWMNormalHints.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                                        ctypes.POINTER(_SizeHints)]
        x.XFlush.argtypes = [ctypes.c_void_p]
        x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.x = x
        self.dpy = x.XOpenDisplay(display.encode() if display else None)
        if not self.dpy:
            raise OSError("cannot open the X11 display")

    def atom(self, name: str) -> int:
        return self.x.XInternAtom(self.dpy, name.encode(), 0)

    def _set_atoms(self, xid: int, prop: str, names: list[str]) -> None:
        arr = (ctypes.c_ulong * len(names))(*(self.atom(n) for n in names))
        self.x.XChangeProperty(self.dpy, xid, self.atom(prop), XA_ATOM, 32, PROP_MODE_REPLACE,
                               ctypes.cast(arr, ctypes.c_void_p), len(names))

    def _set_cardinal(self, xid: int, prop: str, value: int) -> None:
        arr = (ctypes.c_ulong * 1)(value)
        self.x.XChangeProperty(self.dpy, xid, self.atom(prop), XA_CARDINAL, 32,
                               PROP_MODE_REPLACE, ctypes.cast(arr, ctypes.c_void_p), 1)

    def prepare(self, xid: int, layer: str, geometry: tuple[int, int, int, int]) -> None:
        """Da chiamare prima che la finestra compaia: il window manager legge qui il tipo."""
        for prop, value in window_props(layer).items():
            if isinstance(value, list):
                self._set_atoms(xid, prop, value)
            else:
                self._set_cardinal(xid, prop, value)
        self.place(xid, geometry)

    def place(self, xid: int, geometry: tuple[int, int, int, int]) -> None:
        x, y, w, h = geometry
        hints = _SizeHints(flags=P_POSITION | P_SIZE | US_POSITION | US_SIZE | P_WIN_GRAVITY,
                           x=x, y=y, width=w, height=h, win_gravity=SOUTH_WEST_GRAVITY)
        self.x.XSetWMNormalHints(self.dpy, xid, ctypes.byref(hints))
        self.x.XMoveResizeWindow(self.dpy, xid, x, y, w, h)
        self.x.XFlush(self.dpy)

    def close(self) -> None:
        if self.dpy:
            self.x.XCloseDisplay(self.dpy)
            self.dpy = None
