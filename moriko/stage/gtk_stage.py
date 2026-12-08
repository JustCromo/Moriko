"""Il palco GTK4: Moriko sul desktop, in una striscia trasparente sopra la dock.

Due modi, stesso disegno:
- "layer": su Wayland con layer-shell (KDE, Hyprland, Sway, niri, river, Wayfire, COSMIC…);
- "x11": su X11 e su GNOME (via XWayland), finestra trattata come parte del desktop (x11.py).
Disegna la Scene prodotta da Actor; i clic passano attraverso la striscia tranne sopra
Moriko e le cacche (regione d'input della superficie).
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

import gi

from ..ui.gtk_common import StateWatcher, draw_frame, report_once, texture  # carica GTK

gi.require_version("GdkPixbuf", "2.0")
gi.require_foreign("cairo")
import cairo  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402
except (ValueError, ImportError):
    LayerShell = None

from ..app import App  # noqa: E402
from ..errors import MorikoError  # noqa: E402
from ..i18n import Texts  # noqa: E402
from ..ui.launch import open_panel  # noqa: E402
from . import sprites as sprites_mod  # noqa: E402
from . import notify, system  # noqa: E402
from .. import config as config_mod  # noqa: E402
from .actor import Actor, Scene  # noqa: E402

APP_ID = "io.moriko.Stage"
FRAME_MS = 50                 # 20 fotogrammi al secondo bastano alla pixel art
STROKE_TURNS = 3              # cambi di direzione del mouse sopra di lui = una carezza
STROKE_WINDOW = 1.5
STROKE_COOLDOWN = 2.0

CSS = b"""
window.moriko-layer { background: transparent; box-shadow: none; }
"""


def head_rows(sprites: sprites_mod.SpriteSet) -> dict[tuple[str, str], int]:
    """Per ogni animazione, la prima riga con pixel visibili (la cima della testa)."""
    out = {}
    for form, anims in sprites.characters.items():
        for name, anim in anims.items():
            pb = GdkPixbuf.Pixbuf.new_from_file(str(anim.path))
            if not pb.get_has_alpha():
                out[(form, name)] = 0
                continue
            px, stride, nch = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
            top = anim.height
            for y in range(anim.height):
                row = px[y * stride: y * stride + pb.get_width() * nch]
                if any(row[i] for i in range(nch - 1, len(row), nch)):
                    top = y
                    break
            out[(form, name)] = top
    return out


TALL_FRACTION = 0.5     # altezza della striscia durante pallina e raccolta (scelta A)
SYSTEM_SECONDS = 2      # ogni quanto guarda musica e schermo intero

class StageView(Gtk.Widget):
    """Widget che disegna la scena con texture ingrandite senza sfumature (NEAREST)."""

    def __init__(self, actor: Actor, width_hint: int) -> None:
        super().__init__()
        self.actor = actor
        self.width_hint = width_hint
        self.scene = Scene()

    def _anim(self, key: tuple[str, str]) -> sprites_mod.Anim:
        kind, name = key
        if kind == "obj":
            return self.actor.sprites.objects[name]
        form, anim_name = name.split("/")
        return self.actor.sprites.anim(form, anim_name)

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.VERTICAL:
            h = self.actor.strip_height
            return h, h, -1, -1
        return 0, self.width_hint, -1, -1

    def do_size_allocate(self, width, height, baseline):
        self.actor.resize(width)
        # in una finestra ingrandita dal window manager resta appoggiato in fondo
        self.actor.extra_height = max(0, height - self.actor.strip_height)

    def do_snapshot(self, snap):
        for sp in self.scene.sprites:
            anim = self._anim(sp.anim_key)
            draw_frame(snap, texture(anim.path), sp.frame, anim.frames, anim.width,
                       anim.height, sp.x, sp.y, self.actor.scale, sp.mirror, sp.angle)
        if self.scene.glow is not None:          # lampo dell'evoluzione: un cerchio di luce
            x, y, r, alpha = self.scene.glow
            rect = Graphene.Rect().init(x - r, y - r, 2 * r, 2 * r)
            rounded = Gsk.RoundedRect()
            rounded.init_from_rect(rect, r)
            snap.push_rounded_clip(rounded)
            color = Gdk.RGBA()
            color.parse("#fffbe8")
            color.alpha = alpha
            snap.append_color(color, rect)
            snap.pop()


class Stage:
    def __init__(self, gtk_app: Gtk.Application, cfg: dict, backend: str) -> None:
        self.cfg = cfg
        sc = cfg["stage"]
        self.t = Texts(cfg["language"])
        self.moriko = App(cfg=cfg)
        try:
            sprites = sprites_mod.load(Path(sc["sprites_dir"]) if sc["sprites_dir"] else None)
        except sprites_mod.SpriteError as exc:
            raise MorikoError("sprites_invalid", detail=str(exc)) from None
        self.actor = Actor(sprites, scale=sc["scale"], side_margin=sc["side_margin"],
                           walk_speed=sc["walk_speed"],
                           guess_rounds=cfg["play"]["guess_rounds"],
                           acorn_points=cfg["play"]["acorn_points"])
        try:
            self.actor.head_top = head_rows(sprites)
        except GLib.Error as exc:
            raise MorikoError("sprites_invalid", detail=str(exc)) from None
        # Un solo palco per spiritello: il lock resta preso finché il palco è aperto, così
        # CLI e app sanno anche che possono mostrare il soffione della doccia.
        self._stage_lock = self.moriko.store.hold_stage_lock()
        if self._stage_lock is None:
            raise MorikoError("stage_running")
        self._reported: set[str] = set()
        self._stroke: list[float] = []
        self._stroke_dir = 0
        self._stroke_x: float | None = None
        self._last_stroke = 0.0
        self._input_hits: tuple | None = None
        self._height = self.actor.strip_height
        self._monitor_name = sc["monitor"]
        # Reazioni al computer (solo scena): musica e schermo intero, ognuna spegnibile.
        rc = cfg["reactions"]
        self.music = None
        if rc["music"]:
            self.music = system.MusicWatcher(lambda on: setattr(self.actor, "music", on))
        self.hypr = system.hypr_socket() if rc["fullscreen"] else None
        # Notifiche del desktop (impostazioni: notify.*)
        nc = cfg["notify"]
        self.planner = notify.Planner(nc["repeat_hours"] * 3600) if nc["enabled"] else None
        self.sender = None
        if self.planner is not None:
            icon = Path(__file__).resolve().parents[2] / "assets" / "icon" / "moriko-96.png"
            self.sender = notify.Sender(str(icon) if icon.is_file() else "io.moriko.Panel",
                                        open_panel)
        # Impostazioni cambiate (dall'app o a mano): il palco si riavvia con quelle nuove
        self._config_path = config_mod.config_path()
        self._config_stamp = self._stamp()
        GLib.timeout_add_seconds(SYSTEM_SECONDS, self._check_system)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS, len(CSS))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        win = Gtk.ApplicationWindow(application=gtk_app, title="Moriko")
        win.set_decorated(False)
        win.add_css_class("moriko-layer")
        self.win = win
        self.x11 = None
        self.layer = backend == "layer"
        if self.layer and (LayerShell is None or not LayerShell.is_supported()):
            if sc["mode"] == "auto" and os.environ.get("DISPLAY"):   # ripiego: X11/XWayland
                env = dict(os.environ, MORIKO_STAGE_X11="1", GDK_BACKEND="x11")
                os.execve(sys.executable, sys.orig_argv, env)
            raise MorikoError("no_layer_shell")
        if self.layer:
            self._setup_layer(win, sc)
        else:
            self._setup_x11(win)

        # Nella striscia la larghezza la decide il compositor (ancorata ai due lati);
        # su X11 la sceglie Moriko (larga quanto lo schermo).
        self.view = StageView(self.actor, 0)
        win.set_child(self.view)

        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self._on_press)
        self.view.add_controller(click)
        drag = Gtk.GestureDrag(button=1)          # il soffione della doccia si trascina
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.view.add_controller(drag)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", lambda *_: self._reset_stroke())
        self.view.add_controller(motion)
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Control>q"),
                                           Gtk.CallbackAction.new(lambda *_: gtk_app.quit())))
        win.add_controller(keys)

        win.connect("map", lambda *_: (self._measure_monitor(), self._update_input(force=True)))
        self.watcher = StateWatcher(self.moriko, sc["poll_seconds"],
                                    self._on_status,
                                    lambda e: report_once(self.t, self._reported, e))
        GLib.timeout_add(FRAME_MS, self._on_frame)
        win.present()

    # --- impostazione ---------------------------------------------------------

    def _setup_layer(self, win: Gtk.Window, sc: dict) -> None:
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "moriko")
        # Livello "bottom": sopra lo sfondo e sotto le finestre. Le superfici layer-shell
        # appartengono al monitor, non a un workspace: cambiando workspace resta visibile.
        layer = {"background": LayerShell.Layer.BACKGROUND, "bottom": LayerShell.Layer.BOTTOM,
                 "top": LayerShell.Layer.TOP}[sc["layer"]]
        LayerShell.set_layer(win, layer)
        for edge in (LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(win, edge, True)
        LayerShell.set_margin(win, LayerShell.Edge.BOTTOM, sc["bottom_margin"])
        LayerShell.set_exclusive_zone(win, 0)       # non ruba spazio alle finestre
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        if sc["monitor"]:
            monitors = Gdk.Display.get_default().get_monitors()
            for i in range(monitors.get_n_items()):
                m = monitors.get_item(i)
                if m.get_connector() == sc["monitor"]:
                    LayerShell.set_monitor(win, m)
                    break

    def _setup_x11(self, win: Gtk.Window) -> None:
        from . import x11
        try:
            self.x11 = x11.X11()
        except OSError as exc:
            raise MorikoError("no_desktop") from exc
        win.set_resizable(False)
        win.connect("realize", self._on_x11_realize)

    def _x11_monitor(self) -> tuple[int, int, int, int]:
        display = Gdk.Display.get_default()
        mons = display.get_monitors()
        chosen = None
        for i in range(mons.get_n_items()):
            m = mons.get_item(i)
            if self.cfg["stage"]["monitor"] and m.get_connector() == self.cfg["stage"]["monitor"]:
                chosen = m
        if chosen is None and mons.get_n_items():
            chosen = mons.get_item(0)
        if chosen is None:
            return 0, 0, 1280, 720
        g = chosen.get_geometry()
        self._monitor_name = chosen.get_connector() or self._monitor_name
        self.actor.tall_height = max(self.actor.base_height, int(g.height * TALL_FRACTION))
        return g.x, g.y, g.width, g.height

    def _x11_geometry(self) -> tuple[int, int, int, int]:
        from . import x11
        return x11.strip_geometry(self._x11_monitor(), self._height,
                                  self.cfg["stage"]["bottom_margin"])

    def _on_x11_realize(self, win: Gtk.Window) -> None:
        gi.require_version("GdkX11", "4.0")
        from gi.repository import GdkX11
        surface = win.get_surface()
        if not isinstance(surface, GdkX11.X11Surface):
            return
        geom = self._x11_geometry()
        win.set_default_size(geom[2], geom[3])
        self.x11.prepare(surface.get_xid(), self.cfg["stage"]["layer"], geom)
        win.connect("map", lambda *_: self._x11_place())

    def _x11_place(self) -> None:
        surface = self.win.get_surface()
        if self.x11 is None or surface is None or not hasattr(surface, "get_xid"):
            return
        geom = self._x11_geometry()
        self.win.set_default_size(geom[2], geom[3])
        self.x11.place(surface.get_xid(), geom)

    # --- stato -------------------------------------------------------------

    def _act(self, fn) -> bool:
        try:
            fn()
            ok = True
        except MorikoError as err:
            ok = False
            if err.exit_code == 2:
                report_once(self.t, self._reported, err)
        self.watcher.refresh()
        return ok

    def _stamp(self):
        try:
            st = self._config_path.stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def _check_config(self) -> None:
        stamp = self._stamp()
        if stamp == self._config_stamp:
            return
        self._config_stamp = stamp
        try:
            new = config_mod.load()
        except MorikoError as err:              # file sbagliato: si tiene quella di prima
            report_once(self.t, self._reported, err)
            return
        old = {k: v for k, v in self.cfg.items() if k != "app"}
        if {k: v for k, v in new.items() if k != "app"} != old:
            os.execv(sys.executable, sys.orig_argv)     # il lock si chiude da solo

    def _on_status(self, status: dict) -> None:
        self.actor.sync(status, time.monotonic())
        if self.planner is None or self.sender is None:
            return
        now = time.time()
        local = time.localtime(now)
        nc = self.cfg["notify"]
        quiet = notify.in_quiet_hours(local.tm_hour * 60 + local.tm_min, nc["quiet_start"],
                                      nc["quiet_end"])
        for kind, detail in self.planner.update(status, now, quiet):
            self.sender.send(self.t("app.name"), notify.message(kind, detail, status, self.t),
                             self.t("action.open_app"))

    def _check_system(self) -> bool:
        self._check_config()
        if self.music is not None:
            self.music.poll()
        if self.hypr is not None:
            full = system.hypr_fullscreen(self.hypr, self._monitor_name)
            if full is not None:
                self.actor.set_hidden(full)
        return True

    # --- disegno ------------------------------------------------------------

    def _on_frame(self) -> bool:
        now = time.monotonic()
        if self.actor.hidden and not self.view.scene.sprites:
            return True                           # nascosto: niente da muovere né disegnare
        self.actor.tick(now)
        if self.actor.take_bathe_request():
            self._act(self.moriko.bathe)
            self.actor.cancel_shower()            # se la doccia non è riuscita, sparisce
        if self.actor.strip_height != self._height:   # pallina e raccolta: si alza
            self._height = self.actor.strip_height
            self._fit_height()
        result = self.actor.take_play_result()
        if result is not None:
            self._act(lambda: self.moriko.play(*result))
        side = self.actor.take_guess_request()
        if side and not self._act(lambda: self.moriko.guess(side)):
            self.actor.cancel_guess()             # es. troppo stanco: il gioco finisce
        scene = self.actor.scene(now)
        if scene != self.view.scene:
            self.view.scene = scene
            self.view.queue_draw()
        self._update_input()
        return True

    def _update_input(self, force: bool = False) -> None:
        """Solo Moriko e le cacche ricevono i clic: il resto della striscia è trasparente."""
        hits = self.view.scene.hits
        if not force and hits == self._input_hits:
            return
        surface = self.win.get_surface()
        if surface is None:
            return
        rects = [cairo.RectangleInt(h.x, h.y, h.w, h.h) for h in hits]
        surface.set_input_region(cairo.Region(rects))
        self._input_hits = hits

    # --- mouse ------------------------------------------------------------

    def _on_press(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        hit = self.view.scene.hit(x, y)
        if gesture.get_current_button() == 3 and hit is not None:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            open_panel()                  # tasto destro: apre l'app Moriko
            return
        if hit is not None and hit.kind in ("shower", "ball", "band"):
            return                        # trascinamento o guida col mouse
        if hit is None:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if hit.kind == "spirit":
            if self.actor.guess_click(x):         # durante il gioco il clic è una risposta
                return
            self._act(lambda: self.moriko.pet(click=True))
        elif hit.kind == "poop":
            self._act(lambda: self.moriko.clean(hit.ident))

    def _measure_monitor(self) -> None:
        """Durante pallina e raccolta la striscia arriva a metà del monitor."""
        display = Gdk.Display.get_default()
        surface = self.win.get_surface()
        mon = display.get_monitor_at_surface(surface) if surface is not None else None
        if mon is None:
            mons = display.get_monitors()
            mon = mons.get_item(0) if mons.get_n_items() else None
        if mon is not None and not self.cfg["stage"]["monitor"]:
            self._monitor_name = mon.get_connector() or ""
        if mon is not None:
            self.actor.tall_height = max(self.actor.base_height,
                                         int(mon.get_geometry().height * TALL_FRACTION))

    def _fit_height(self) -> None:
        """La striscia cambia altezza: GTK ricalcola, la superficie segue."""
        self.view.queue_resize()
        if self.x11 is not None:              # X11: Moriko sposta e ridimensiona da sé
            self._x11_place()
        else:
            # GTK ricorda la misura più grande: per tornare bassa va reimpostata
            self.win.set_default_size(0, self._height)
        self._input_hits = None

    def _on_drag_end(self, *_args) -> None:
        now = time.monotonic()
        self.actor.end_shower_drag(now)
        self.actor.release_ball(now)

    def _on_drag_begin(self, gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        if self.actor.begin_ball_drag(x, y, time.monotonic()):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        elif self.actor.begin_shower_drag(x, y):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        else:
            gesture.set_state(Gtk.EventSequenceState.DENIED)

    def _on_drag_update(self, gesture: Gtk.GestureDrag, dx: float, dy: float) -> None:
        ok, x, y = gesture.get_start_point()
        if ok:
            self.actor.drag_shower(x + dx, y + dy)
            self.actor.drag_ball(x + dx, y + dy, time.monotonic())

    def _reset_stroke(self) -> None:
        self._stroke.clear()
        self._stroke_dir = 0
        self._stroke_x = None

    def _on_motion(self, _ctrl, x: float, y: float) -> None:
        """Carezza: il mouse va avanti e indietro sopra di lui (senza cliccare)."""
        if self.actor.catch is not None:   # raccolta: il mouse lo guida
            self.actor.steer(x)
            return
        hit = self.view.scene.hit(x, y)
        if hit is None or hit.kind != "spirit":
            self._reset_stroke()
            return
        if self._stroke_x is None:
            self._stroke_x = x
            return
        dx = x - self._stroke_x
        if abs(dx) < 2 * self.actor.scale:
            return
        self._stroke_x = x
        direction = 1 if dx > 0 else -1
        now = time.monotonic()
        if self._stroke_dir and direction != self._stroke_dir:
            self._stroke = [t for t in self._stroke if now - t < STROKE_WINDOW] + [now]
            if len(self._stroke) >= STROKE_TURNS and now - self._last_stroke >= STROKE_COOLDOWN:
                self._last_stroke = now
                self._stroke.clear()
                self._act(lambda: self.moriko.pet(click=False))
        self._stroke_dir = direction


def run(cfg: dict, backend: str) -> int:
    if os.environ.get("MORIKO_NO_DISPLAY") == "1":   # impostata dai test: mai finestre vere
        raise RuntimeError("MORIKO_NO_DISPLAY is set: refusing to open a window")
    gtk_app = Gtk.Application(application_id=APP_ID,
                              flags=Gio.ApplicationFlags.NON_UNIQUE)
    holder: dict = {}
    GLib.set_prgname(APP_ID)          # su X11 diventa la classe della finestra (icona, menu)

    def activate(app: Gtk.Application) -> None:
        if "stage" in holder:            # già aperto: un solo palco alla volta
            holder["stage"].win.present()
            return
        try:
            holder["stage"] = Stage(app, cfg, backend)
        except MorikoError as err:
            holder["error"] = err
            app.quit()

    gtk_app.connect("activate", activate)
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_: gtk_app.quit() or False)
    code = gtk_app.run([sys.argv[0]])
    if "error" in holder:
        raise holder["error"]
    return code
