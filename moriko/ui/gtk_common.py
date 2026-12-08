"""Pezzi GTK condivisi tra palco e app: pixel art nitida e osservatore dello stato."""

from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

MIN_GTK = (4, 10)      # scala "nearest" per la pixel art
if (Gtk.get_major_version(), Gtk.get_minor_version()) < MIN_GTK:
    raise ImportError(f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()} found, "
                      f"{MIN_GTK[0]}.{MIN_GTK[1]}+ needed")

from ..app import App  # noqa: E402
from ..errors import MorikoError  # noqa: E402

_TEXTURES: dict[str, Gdk.Texture] = {}


def texture(path: Path) -> Gdk.Texture:
    key = str(path)
    if key not in _TEXTURES:
        _TEXTURES[key] = Gdk.Texture.new_from_filename(key)
    return _TEXTURES[key]


def draw_frame(snap: Gtk.Snapshot, tex: Gdk.Texture, frame: int, frames: int, fw: int, fh: int,
               x: float, y: float, scale: int, mirror: bool = False, angle: int = 0) -> None:
    """Disegna il fotogramma `frame` di un foglio orizzontale, ingrandito senza sfumature."""
    w, h = fw * scale, fh * scale
    snap.save()
    if angle % 360:                    # rotazione attorno al centro (a scatti di 90°)
        cx, cy = x + w / 2, y + h / 2
        snap.translate(Graphene.Point().init(cx, cy))
        snap.rotate(angle % 360)
        snap.translate(Graphene.Point().init(-cx, -cy))
    if mirror:
        cx = x + w / 2
        snap.translate(Graphene.Point().init(cx, 0))
        snap.scale(-1, 1)
        snap.translate(Graphene.Point().init(-cx, 0))
    snap.push_clip(Graphene.Rect().init(x, y, w, h))
    snap.append_scaled_texture(tex, Gsk.ScalingFilter.NEAREST,
                               Graphene.Rect().init(x - frame * w, y, frames * w, h))
    snap.pop()
    snap.restore()


class PixelImage(Gtk.Widget):
    """Un fotogramma di pixel art a ingrandimento intero (anche icone 16x16: frames=1)."""

    def __init__(self, scale: int = 2) -> None:
        super().__init__()
        self.scale = scale
        self._src: tuple | None = None   # (path, frame, frames, fw, fh)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)

    def show_frame(self, path: Path, frame: int, frames: int, fw: int, fh: int) -> None:
        src = (path, frame, frames, fw, fh)
        if src == self._src:
            return
        resize = self._src is None or self._src[3:] != src[3:]
        self._src = src
        if resize:
            self.queue_resize()
        self.queue_draw()

    def show_icon(self, path: Path, size: int = 16) -> None:
        self.show_frame(path, 0, 1, size, size)

    def do_measure(self, orientation, for_size):
        if self._src is None:
            return 0, 0, -1, -1
        size = (self._src[3] if orientation == Gtk.Orientation.HORIZONTAL else self._src[4])
        return size * self.scale, size * self.scale, -1, -1

    silhouette: bool = False      # album: forme non ancora viste, solo la sagoma

    def do_snapshot(self, snap):
        if self._src is None:
            return
        path, frame, frames, fw, fh = self._src
        if self.silhouette:           # colori azzerati, resta la forma (alfa) in un viola scuro
            m = Graphene.Matrix()
            m.init_from_float([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1])
            v = Graphene.Vec4()
            v.init(0.42, 0.36, 0.5, 0)
            snap.push_color_matrix(m, v)
        draw_frame(snap, texture(path), frame, frames, fw, fh, 0, 0, self.scale)
        if self.silhouette:
            snap.pop()


class StateWatcher:
    """Chiama `on_status(status)` ogni `poll` secondi e subito dopo ogni cambio dello stato
    (comandi dati da CLI, isola, palco o app)."""

    def __init__(self, moriko: App, poll: float, on_status, on_error=None) -> None:
        self.moriko = moriko
        self.on_status = on_status
        self.on_error = on_error or (lambda err: None)
        self._pending = False
        self._monitor = None
        self.stopped = False
        self.refresh()
        self._timer = GLib.timeout_add(int(poll * 1000), self._poll)
        try:
            moriko.store.ensure_dir()
            gfile = Gio.File.new_for_path(str(moriko.store.dir))
            self._monitor = gfile.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self._monitor.connect("changed", self._changed)
        except (GLib.Error, MorikoError):
            pass

    def _changed(self, _mon, f, other, _event) -> None:
        names = {f.get_basename(), other.get_basename() if other else None}
        if names & {"state.json", "album.json"} and not self._pending:
            self._pending = True
            GLib.timeout_add(120, self._debounced)

    def _debounced(self) -> bool:
        self._pending = False
        self.refresh()
        return False

    def _poll(self) -> bool:
        if self.stopped:
            return False
        self.refresh()
        return True

    def stop(self) -> None:
        """Smette di guardare (la finestra che lo usa è stata chiusa o rifatta)."""
        self.stopped = True
        if self._monitor is not None:
            self._monitor.cancel()

    def refresh(self) -> None:
        if self.stopped:
            return
        try:
            status = self.moriko.status()
        except MorikoError as err:
            self.on_error(err)
            status = {"schema": 1, "phase": "none", "notices": []}
        self.on_status(status)


def report_once(t, seen: set, err: MorikoError) -> None:
    if err.code not in seen:
        seen.add(err.code)
        print(f"moriko: {t('error.' + err.code, **err.values)}", file=sys.stderr)


class Backdrop(Gtk.Widget):
    """Lo schermo dell'app disegnato in pixel art: il paesaggio (appoggiato in basso, alla
    stessa scala dello spiritello) e sopra le cose del prato, come l'orticello.

    `items` sono (texture, fotogramma, fotogrammi, larghezza, altezza, x, y) in pixel del
    paesaggio; `dim` scurisce tutto (luce spenta)."""

    def __init__(self, scale: int) -> None:
        super().__init__()
        self.scale = scale
        self.bg: Path | None = None
        self.bg_size = (75, 100)
        self.items: list[tuple] = []
        self.dim = 0.0
        self._sky: dict[str, Gdk.RGBA] = {}
        self.set_hexpand(True)
        self.set_vexpand(True)

    def set_scene(self, bg: Path | None, bg_size: tuple[int, int], items: list[tuple],
                  dim: float) -> None:
        scene = (bg, bg_size, items, dim)
        if scene != (self.bg, self.bg_size, self.items, self.dim):
            self.bg, self.bg_size, self.items, self.dim = scene
            self.queue_draw()

    def origin(self) -> tuple[float, float]:
        """Dove cade l'angolo in alto a sinistra del paesaggio, nel widget."""
        bw, bh = self.bg_size
        return ((self.get_width() - bw * self.scale) / 2, self.get_height() - bh * self.scale)

    def _sky_color(self, path: Path) -> Gdk.RGBA:
        """Il colore del cielo in alto: riempie lo spazio se lo schermo è più alto."""
        key = str(path)
        if key not in self._sky:
            from gi.repository import GdkPixbuf
            pb = GdkPixbuf.Pixbuf.new_from_file(key)
            px = pb.get_pixels()
            i = (pb.get_width() // 2) * pb.get_n_channels()
            c = Gdk.RGBA()
            c.red, c.green, c.blue, c.alpha = px[i] / 255, px[i + 1] / 255, px[i + 2] / 255, 1
            self._sky[key] = c
        return self._sky[key]

    def do_snapshot(self, snap):
        if self.bg is None:
            return
        w, h = self.get_width(), self.get_height()
        snap.append_color(self._sky_color(self.bg), Graphene.Rect().init(0, 0, w, h))
        x0, y0 = self.origin()
        bw, bh = self.bg_size
        draw_frame(snap, texture(self.bg), 0, 1, bw, bh, x0, y0, self.scale)
        for tex, frame, frames, fw, fh, x, y in self.items:
            draw_frame(snap, tex, frame, frames, fw, fh, x0 + x * self.scale,
                       y0 + y * self.scale, self.scale)
        if self.dim > 0:
            c = Gdk.RGBA()
            c.red, c.green, c.blue, c.alpha = 0.04, 0.03, 0.12, self.dim
            snap.append_color(c, Graphene.Rect().init(0, 0, w, h))
