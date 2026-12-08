"""L'app Moriko: una finestrella kawaii a tema bosco fatato, per vedere e curare lo spiritello.

Come un Tamagotchi: a sinistra lo "schermo", una radura con alberi tondi, un funghetto e le
lucciole, dove lo spiritello vive in grande e parla in un fumetto; a destra i bisogni come
barre a caramella e i pulsanti tondi pastello. Palette fissa (non segue il tema del sistema):
l'aspetto è parte dell'identità di Moriko. Misura fissa, orizzontale.
Su Hyprland bordo e angoli li disegna il compositor, come per tutte le altre finestre.
Si apre con `moriko panel` o con il tasto destro su Moriko.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

from .gtk_common import Backdrop, PixelImage, StateWatcher, report_once, texture  # GTK per primo
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import lines as lines_mod
from .. import autostart  # noqa: E402
from .. import config as config_mod  # noqa: E402
from ..app import App  # noqa: E402
from ..errors import MorikoError  # noqa: E402
from ..i18n import Texts  # noqa: E402
from ..stage import sprites as sprites_mod  # noqa: E402
from . import settings as st  # noqa: E402
from . import viewmodel as vm  # noqa: E402


def draw_round_icon(cr, kind: str, w: int, h: int, color) -> None:
    """Le icone dei pulsantini tondi, a tratto arrotondato e centrate nel loro quadrato."""
    import math
    cr.set_source_rgba(color.red, color.green, color.blue, color.alpha)
    cx, cy, r = w / 2, h / 2, min(w, h) / 2
    cr.set_line_cap(1)            # ROUND
    cr.set_line_join(1)
    cr.set_line_width(2.6)
    if kind == "close":
        d = r * 0.55
        cr.move_to(cx - d, cy - d); cr.line_to(cx + d, cy + d)
        cr.move_to(cx + d, cy - d); cr.line_to(cx - d, cy + d)
        cr.stroke()
    elif kind == "back":
        d = r * 0.78
        cr.move_to(cx + d * 0.45, cy - d); cr.line_to(cx - d * 0.55, cy); cr.line_to(cx + d * 0.45, cy + d)
        cr.stroke()
    else:                         # gear: 8 denti, foro al centro
        teeth, outer, inner = 8, r * 0.98, r * 0.72
        for i in range(teeth * 2):
            a = math.pi * i / teeth
            rr = outer if i % 2 == 0 else inner
            for da in (-math.pi / teeth * 0.42, math.pi / teeth * 0.42):
                x, y = cx + rr * math.cos(a + da), cy + rr * math.sin(a + da)
                if i == 0 and da < 0:
                    cr.move_to(x, y)
                else:
                    cr.line_to(x, y)
        cr.close_path()
        cr.new_sub_path()
        cr.arc_negative(cx, cy, r * 0.34, 0, -2 * math.pi)
        cr.set_fill_rule(1)       # EVEN_ODD
        cr.fill()

APP_ID = "io.moriko.Panel"
WIDTH = 720
HEIGHT = 440           # finestra a misura fissa, orizzontale: le pagine non la cambiano mai
SCREEN_W = 320
TOAST_SECONDS = 3
PORTRAIT_SCALE = 4
GRASS = 44             # altezza del prato nello schermo (anche nel CSS)

# Colore pastello di ogni bisogno e di ogni pulsante (classi CSS)
NEED_COLORS = {"satiety": "peach", "happiness": "pink", "hygiene": "sky", "energy": "lilac",
               "health": "mint"}
ACTION_COLORS = {"feed": "peach", "clean": "sky", "play": "pink", "medicine": "mint",
                 "light": "lilac", "nap": "lilac", "egg": "yellow", "goodbye": "pink",
                 "garden": "mint", "story": "lilac", "vacation": "peach"}
# Colore d'accento scelto nelle impostazioni: ridefinisce il rosa dei pulsanti
ACCENT_CSS = {
    "pink": "",
    "mint": "@define-color pink #9fe3c4; @define-color berry #2e9e74;",
    "lavender": "@define-color pink #cdb8ff; @define-color berry #8a5fd6;",
}
_accent_provider = None
# Lucciole (classe di animazione, x, y) e fiorellini sul prato (colore, x)
FIREFLIES = (("f1", 40, 70), ("f2", 250, 50), ("f3", 120, 120), ("f4", 270, 150),
             ("f2", 70, 180), ("f3", 200, 95))
FLOWERS = (("pink", 30), ("white", 64), ("pink", 236), ("lilac", 270), ("white", 208))

CSS = b"""
@define-color ink #4a3b52;
@define-color ink_soft #8a7a8f;
@define-color cream #fff9ec;
@define-color moss #8fcf8a;
@define-color moss_deep #5a9e6e;
@define-color leaf #c8ebb5;
@define-color line #d9ecc9;
@define-color pink #ffadc8;
@define-color peach #ffd09e;
@define-color sky #abdcff;
@define-color lilac #cfbaff;
@define-color mint #aeead0;
@define-color yellow #ffe58f;
@define-color berry #ff6f91;
@define-color cap #ff8b8b;

window.moriko-panel {
  background: radial-gradient(circle at 92% 8%, alpha(@pink, 0.35) 0, transparent 140px),
              radial-gradient(circle at 8% 96%, alpha(@leaf, 0.7) 0, transparent 160px),
              linear-gradient(160deg, @cream 0%, #f1fbe9 100%);
  border: 3px solid @moss; border-radius: 26px; color: @ink;
  font-family: "Nunito", "Quicksand", "M PLUS Rounded 1c", "Comfortaa", "Lato", sans-serif;
}
window.moriko-panel.compositor-frame { border: none; border-radius: 0; }
window.moriko-panel label { color: @ink; }
window.moriko-panel label.moriko-dim { color: @ink_soft; }
.moriko-title { font-size: 1.7em; font-weight: 900; letter-spacing: 0.5px; }
.moriko-chip { font-size: 0.8em; font-weight: 800; padding: 2px 10px; border-radius: 99px;
               background: alpha(white, 0.8); border: 2px solid @line; }

/* pulsantini in alto */
button.moriko-round { min-width: 36px; min-height: 36px; padding: 0; border-radius: 99px;
  background: white; background-image: none; border: 2px solid @line; box-shadow: none;
  color: @berry; }
button.moriko-round:hover { background: #fff0f5; }
button.moriko-pill { padding: 3px 14px 3px 8px; border-radius: 99px; min-height: 30px;
  background: white; background-image: none; border: 2px solid @line; box-shadow: none; }
button.moriko-pill:hover { background: #fff0f5; }
button.moriko-pill label { font-weight: 800; }

/* lo schermo: una radura nel bosco */
.moriko-screen { margin: 16px 0 16px 16px; border-radius: 24px; border: 4px solid white;
  box-shadow: 0 0 0 3px @moss, 0 6px 0 0 alpha(@moss_deep, 0.35); }
.moriko-screen.day { background: linear-gradient(180deg, #d6f1ff 0%, #f0fbe6 75%); }
.moriko-screen.dusk { background: linear-gradient(180deg, #ffc9b5 0%, #ffe8c8 75%); }
.moriko-screen.night { background:
    radial-gradient(circle at 20% 14%, white 0 1.5px, transparent 2px),
    radial-gradient(circle at 70% 9%, white 0 1.5px, transparent 2px),
    radial-gradient(circle at 48% 24%, alpha(white, 0.7) 0 1px, transparent 2px),
    linear-gradient(180deg, #3b3570 0%, #5f5a9c 75%); }
.moriko-screen.dark { background:
    radial-gradient(circle at 22% 16%, alpha(white, 0.5) 0 1px, transparent 2px),
    radial-gradient(circle at 72% 10%, alpha(white, 0.5) 0 1px, transparent 2px),
    linear-gradient(180deg, #1f1b3b 0%, #2f2b55 75%); }
.tree { border-radius: 99px; background: radial-gradient(circle at 35% 30%, #a9df98, #6fb878); }
.tree.far { background: radial-gradient(circle at 35% 30%, #c3e9b3, #94cf95); }
.trunk { background: #c39a78; border-radius: 4px 4px 0 0; }
.moriko-screen.night .tree, .moriko-screen.dark .tree { background:
    radial-gradient(circle at 35% 30%, #5f8f78, #3f6b5c); }
.moriko-screen.night .tree.far, .moriko-screen.dark .tree.far { background:
    radial-gradient(circle at 35% 30%, #6d8c8a, #4f6f70); }
.moriko-screen.night .trunk, .moriko-screen.dark .trunk { background: #7c6660; }
.cap { border-radius: 99px 99px 10px 10px; background:
    radial-gradient(circle at 30% 45%, white 0 3px, transparent 4px),
    radial-gradient(circle at 68% 35%, white 0 2.5px, transparent 3.5px),
    radial-gradient(circle at 52% 70%, white 0 2px, transparent 3px), @cap; }
.stem { border-radius: 4px 4px 6px 6px; background: #fff2dc; }
.moriko-grass { min-height: 44px; border-radius: 0 0 20px 20px;
  background: linear-gradient(180deg, #b9ecb0 0%, #8ed49a 100%);
  box-shadow: inset 0 3px 0 alpha(white, 0.4); }
.moriko-screen.night .moriko-grass { background: linear-gradient(180deg, #5f9a80, #437a65); }
.moriko-screen.dark .moriko-grass { background: linear-gradient(180deg, #3b5c53, #2b463f); }
.flower { min-width: 7px; min-height: 7px; border-radius: 99px; }
.flower.pink { background: @pink; }
.flower.white { background: white; }
.flower.lilac { background: @lilac; }
.firefly { min-width: 6px; min-height: 6px; border-radius: 99px; background: #fff7a8;
  box-shadow: 0 0 6px 3px alpha(#fff3a0, 0.8); opacity: 0.25; }
.moriko-screen.day .firefly { opacity: 0.0; animation: none; }
.firefly.f1 { animation: twinkle 2.3s ease-in-out infinite; }
.firefly.f2 { animation: twinkle 3.1s ease-in-out infinite; }
.firefly.f3 { animation: twinkle 2.7s ease-in-out infinite reverse; }
.firefly.f4 { animation: twinkle 3.7s ease-in-out infinite; }
@keyframes twinkle { 0% { opacity: 0.15; } 50% { opacity: 1; } 100% { opacity: 0.15; } }
.moriko-bubble { background: white; border-radius: 18px; padding: 6px 12px; margin: 12px;
  border: 2px solid @line; box-shadow: 0 3px 0 alpha(@moss, 0.6); }
.moriko-bubble label { font-weight: 800; }

/* bisogni: barre a caramella */
.moriko-card { padding: 12px 14px; border-radius: 22px; background: alpha(white, 0.85);
  border: 2px solid @line; }
.moriko-need-label { font-size: 0.85em; font-weight: 800; }
levelbar.candy trough { min-height: 12px; border-radius: 99px; padding: 0;
  background: #eef3e6; border: none; box-shadow: none; }
levelbar.candy block { border-radius: 99px; min-height: 12px; border: none; }
levelbar.candy block.empty { background: transparent; }
levelbar.candy.peach block.filled { background: @peach; }
levelbar.candy.pink block.filled { background: @pink; }
levelbar.candy.sky block.filled { background: @sky; }
levelbar.candy.lilac block.filled { background: @lilac; }
levelbar.candy.mint block.filled { background: @mint; }
levelbar.candy.low block.filled { background: @yellow; }
levelbar.candy.critical block.filled { background: @berry; }

/* pulsanti tondi pastello */
button.candy { min-width: 54px; min-height: 54px; padding: 0; border-radius: 99px;
  background-image: none; border: 3px solid white; box-shadow: 0 4px 0 alpha(@ink, 0.15);
  transition: all 120ms ease-out; }
button.candy:hover { box-shadow: 0 6px 0 alpha(@ink, 0.15); margin-top: -2px; }
button.candy:active { box-shadow: 0 1px 0 alpha(@ink, 0.15); margin-top: 3px; }
button.candy:disabled { background: #eceae4; opacity: 0.55; }
button.candy.peach { background-color: @peach; }
button.candy.pink { background-color: @pink; }
button.candy.sky { background-color: @sky; }
button.candy.mint { background-color: @mint; }
button.candy.lilac { background-color: @lilac; }
button.candy.yellow { background-color: @yellow; }
button.candy.urgent { border-color: @berry; animation: moriko-bounce 1.1s ease-in-out infinite; }
@keyframes moriko-bounce { 0% { margin-top: 0; } 50% { margin-top: -6px; } 100% { margin-top: 0; } }
.candy-label { font-size: 0.8em; font-weight: 800; }

/* menu dei gruppi */
popover.moriko-pop > contents { background: @cream; border-radius: 20px; padding: 6px;
  border: 2px solid @moss; }
popover.moriko-pop label { color: @ink; }
button.moriko-row { border-radius: 14px; padding: 6px 10px; background: transparent;
  background-image: none; border: none; box-shadow: none; }
button.moriko-row:hover { background: #fff0f5; }
button.moriko-row.suggested { background: alpha(@pink, 0.35); }

.moriko-message { font-size: 0.9em; font-weight: 700; }
.moriko-foot { font-size: 0.8em; }
.moriko-toast { padding: 10px 16px; border-radius: 20px; font-weight: 800;
  background: white; color: @ink; border: 2px solid @pink; box-shadow: 0 4px 0 alpha(@pink, 0.5); }

/* album e collezione */
.moriko-heading { font-weight: 900; font-size: 1.3em; }
.moriko-slot { padding: 8px 6px; border-radius: 20px; background: white; border: 2px solid @line;
  min-width: 108px; }
.moriko-slot.seen { background: linear-gradient(180deg, #e3f5ff, #f2fbe8); border-color: @moss; }
.moriko-slot label { font-weight: 800; font-size: 0.85em; }
.moriko-album-card { padding: 8px 10px; border-radius: 18px; background: white;
  border: 2px solid @line; }
.moriko-album-title { font-weight: 900; }
scrolledwindow.moriko-scroll, scrolledwindow.moriko-scroll > viewport { background: transparent; }

/* impostazioni: controlli disegnati da Moriko, non dal tema di sistema */
.moriko-card-title { font-weight: 900; font-size: 1.05em; margin-bottom: 2px; }
.moriko-setting { font-weight: 800; font-size: 0.9em; }
.moriko-hint { font-size: 0.78em; }
.moriko-seg { background: #eef3e6; border-radius: 99px; padding: 3px; }
button.seg { border-radius: 99px; padding: 3px 10px; min-height: 24px; background: transparent;
  background-image: none; border: none; box-shadow: none; }
button.seg label { font-weight: 800; font-size: 0.85em; color: @ink_soft; }
button.seg:hover { background: alpha(white, 0.7); }
button.seg.on { background: white; box-shadow: 0 2px 0 alpha(@pink, 0.8); }
button.seg.on label { color: @ink; }
button.moriko-picker { border-radius: 99px; padding: 3px 12px; min-height: 26px;
  background: white; background-image: none; border: 2px solid @line; box-shadow: none; }
button.moriko-picker:hover { background: #fff0f5; }
button.moriko-picker label { font-weight: 800; }
button.moriko-row.on { background: alpha(@pink, 0.35); }
button.moriko-toggle { min-width: 46px; min-height: 26px; padding: 0; border-radius: 99px;
  background: #e3e8dc; background-image: none; border: none; box-shadow: none;
  transition: background 150ms ease-out; }
button.moriko-toggle.on { background: @pink; }
.moriko-knob { min-width: 20px; min-height: 20px; margin: 3px; border-radius: 99px;
  background: white; box-shadow: 0 1px 2px alpha(@ink, 0.3); }

/* tema scuro: il bosco di notte */
window.moriko-panel.dark {
  background: radial-gradient(circle at 92% 8%, alpha(@lilac, 0.25) 0, transparent 140px),
              radial-gradient(circle at 8% 96%, alpha(#5f9a80, 0.4) 0, transparent 160px),
              linear-gradient(160deg, #2a2644 0%, #1f2d2c 100%);
  color: #f4ecf8; }
window.moriko-panel.dark label { color: #f4ecf8; }
window.moriko-panel.dark label.moriko-dim { color: #bfb0cb; }
window.moriko-panel.dark .moriko-card, window.moriko-panel.dark .moriko-chip,
window.moriko-panel.dark .moriko-slot, window.moriko-panel.dark .moriko-album-card,
window.moriko-panel.dark .moriko-bubble, window.moriko-panel.dark .moriko-toast {
  background: alpha(#3b3659, 0.92); border-color: #565081; }
window.moriko-panel.dark .moriko-slot.seen { background: linear-gradient(180deg, #34406a, #2d4a40); }
window.moriko-panel.dark button.moriko-round, window.moriko-panel.dark button.moriko-pill {
  background: #3b3659; border-color: #565081; }
window.moriko-panel.dark button.moriko-round:hover, window.moriko-panel.dark button.moriko-pill:hover { background: #4a4470; }
window.moriko-panel.dark button.moriko-round { color: #ffb3cc; }
window.moriko-panel.dark levelbar.candy trough { background: #2c2944; }
window.moriko-panel.dark popover.moriko-pop > contents { background: #2f2b4a; border-color: #565081; }
window.moriko-panel.dark button.moriko-row:hover { background: #4a4470; }
window.moriko-panel.dark button.candy { border-color: #3b3659; }
window.moriko-panel.dark .moriko-seg { background: #2c2944; }
window.moriko-panel.dark button.seg.on { background: #4a4470; }
window.moriko-panel.dark button.seg label { color: #bfb0cb; }
window.moriko-panel.dark button.seg.on label { color: #f4ecf8; }
window.moriko-panel.dark button.moriko-picker { background: #3b3659; border-color: #565081; }
window.moriko-panel.dark button.moriko-picker:hover { background: #4a4470; }
window.moriko-panel.dark button.moriko-toggle { background: #4a4470; }
window.moriko-panel.dark button.moriko-toggle.on { background: @pink; }
window.moriko-panel.dark button.moriko-row.on { background: alpha(@pink, 0.25); }

"""

_css_loaded = False


def compositor_draws_frame(env=os.environ) -> bool:
    """True se il compositor disegna già bordo e angoli delle finestre (Hyprland): allora
    l'app non ne disegna di suoi, e il bordo coincide con quello delle altre finestre."""
    return bool(env.get("HYPRLAND_INSTANCE_SIGNATURE"))


def _deco(css: str, w: int, h: int, x: int, y: int, bottom: bool = False) -> Gtk.Widget:
    """Un elemento decorativo dello schermo (albero, fungo, fiore, lucciola) in posizione fissa:
    x dal bordo sinistro, y dall'alto (o dal basso se bottom)."""
    box = Gtk.Box(css_classes=css.split(), halign=Gtk.Align.START, can_target=False,
                  valign=Gtk.Align.END if bottom else Gtk.Align.START)
    box.set_size_request(w, h)
    box.set_margin_start(max(0, x))
    if bottom:
        box.set_margin_bottom(y)
    else:
        box.set_margin_top(y)
    return box


class Panel:
    def __init__(self, gtk_app: Gtk.Application, cfg: dict, page: str = "main",
                 on_replace=None) -> None:
        global _css_loaded
        self.gtk_app = gtk_app
        self.on_replace = on_replace
        self.alive = True
        self.cfg = cfg
        self.t = Texts(cfg["language"])
        self.moriko = App(cfg=cfg)
        sdir = cfg["stage"]["sprites_dir"]
        try:
            self.sprites = sprites_mod.load(Path(sdir) if sdir else None)
        except sprites_mod.SpriteError as exc:
            raise MorikoError("sprites_invalid", detail=str(exc)) from None
        self._seen_errors: set[str] = set()
        self.view: vm.View | None = None
        self.status: dict | None = None
        self._anim_key = None
        self._anim_start = time.monotonic()
        self._toast_id = 0
        self._news_shown = 0
        self._popovers: list[Gtk.Popover] = []
        self._setting_pops: list[Gtk.Popover] = []
        self._actions_key = None

        global _accent_provider
        if not _css_loaded:
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS, len(CSS))
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
            _accent_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(),
                                                      _accent_provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
            _css_loaded = True
        accent = ACCENT_CSS.get(cfg["app"]["accent"], "") or "/* rosa */"
        _accent_provider.load_from_data(accent, len(accent))

        Gtk.Window.set_default_icon_name(APP_ID)      # l'icona installata da install.sh
        win = Gtk.ApplicationWindow(application=gtk_app, title=self.t("app.name"))
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_default_size(WIDTH, HEIGHT)
        win.set_size_request(WIDTH, HEIGHT)
        win.add_css_class("moriko-panel")
        if compositor_draws_frame():           # Hyprland: bordo e angoli come le altre finestre
            win.add_css_class("compositor-frame")
        if cfg["app"]["theme"] == "dark":
            win.add_css_class("dark")
        self.win = win

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               vhomogeneous=True, hhomogeneous=True)
        self.stack.add_named(self._build_main(), "main")
        self.stack.add_named(self._build_album(), "album")
        self.stack.add_named(self._build_settings(), "settings")
        self.stack.set_visible_child_name(page)
        # l'esito delle azioni compare sopra il contenuto, in basso: la finestra non cambia
        self.toast = Gtk.Label(wrap=True, max_width_chars=34, justify=Gtk.Justification.CENTER,
                               css_classes=["moriko-toast"])
        # nello spazio libero della colonna destra, tra i bisogni e i pulsanti
        self.toast_revealer = Gtk.Revealer(child=self.toast, margin_bottom=150,
                                           margin_end=16, halign=Gtk.Align.END,
                                           valign=Gtk.Align.END, can_target=False,
                                           transition_type=Gtk.RevealerTransitionType.CROSSFADE)
        overlay = Gtk.Overlay(child=self.stack)
        overlay.add_overlay(self.toast_revealer)
        win.set_child(overlay)

        keys = Gtk.ShortcutController()
        for accel in ("Escape", "<Control>q", "<Control>w"):
            keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string(accel),
                                               Gtk.CallbackAction.new(lambda *_: win.close())))
        win.add_controller(keys)

        self.watcher = StateWatcher(self.moriko, cfg["stage"]["poll_seconds"], self._on_status,
                                    lambda e: report_once(self.t, self._seen_errors, e))
        GLib.timeout_add(100, self._animate)
        win.present()

    # --- costruzione ----------------------------------------------------------

    def _build_screen(self) -> Gtk.Widget:
        """La radura: cielo, alberi, fungo, prato fiorito, lucciole, lo spiritello e il fumetto."""
        self.screen = Gtk.Overlay(css_classes=["moriko-screen", "day"],
                                  overflow=Gtk.Overflow.HIDDEN)
        self.screen.set_size_request(SCREEN_W, -1)
        self.backdrop = Backdrop(PORTRAIT_SCALE)
        painted = bool(self.sprites.backgrounds)     # paesaggi in pixel art negli sprite
        ground = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ground.append(Gtk.Box(vexpand=True))
        ground.append(Gtk.Box(css_classes=["moriko-grass"]))
        self.screen.set_child(self.backdrop if painted else ground)
        decos = [] if painted else [
            _deco("tree far", 96, 96, 0, GRASS + 18, True),        # alberi lontani
            _deco("tree far", 80, 80, 236, GRASS + 30, True),
            _deco("trunk", 12, 34, 24, GRASS - 4, True),           # albero a sinistra
            _deco("tree", 76, 76, 0, GRASS + 24, True),
            _deco("trunk", 12, 28, 268, GRASS - 4, True),          # albero a destra
            _deco("tree", 62, 62, 240, GRASS + 20, True),
            _deco("stem", 10, 14, 216, GRASS - 16, True),          # funghetto
            _deco("cap", 26, 16, 208, GRASS - 4, True),
        ]
        if not painted:      # sprite vecchi senza paesaggi: la radura disegnata col CSS
            decos += [_deco(f"flower {c}", 7, 7, x, 10 + (x % 3) * 8, True) for c, x in FLOWERS]
            decos += [_deco(f"firefly {c}", 6, 6, x, y) for c, x, y in FIREFLIES]
        for d in decos:
            self.screen.add_overlay(d)
        self.portrait = PixelImage(scale=PORTRAIT_SCALE)
        self.portrait.set_valign(Gtk.Align.END)
        # piedi sul prato: l'ancora degli sprite è 2 px sopra il fondo del fotogramma
        below_feet = (self.sprites.frame_size[1] - self.sprites.anchor[1]) * PORTRAIT_SCALE
        if painted:          # sulla riga del terreno del paesaggio
            bh = self.sprites.bg_size[1]
            self.portrait.set_margin_bottom((bh - self.sprites.ground_y) * PORTRAIT_SCALE
                                            - below_feet)
        else:
            self.portrait.set_margin_bottom(GRASS - below_feet - 16)
        self.screen.add_overlay(self.portrait)
        bubble = Gtk.Box(spacing=6, css_classes=["moriko-bubble"], halign=Gtk.Align.START,
                         valign=Gtk.Align.START)
        self.bubble_icon = PixelImage(scale=1)
        self.bubble_text = Gtk.Label(wrap=True, max_width_chars=22, xalign=0)
        bubble.append(self.bubble_icon)
        bubble.append(self.bubble_text)
        self.screen.add_overlay(bubble)
        return Gtk.WindowHandle(child=self.screen)   # si sposta trascinando lo schermo

    def _build_main(self) -> Gtk.Widget:
        page = Gtk.Box(spacing=16)
        page.append(self._build_screen())

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True,
                       margin_top=16, margin_end=16, margin_bottom=16)
        top = Gtk.Box(spacing=6)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, spacing=4)
        self.title = Gtk.Label(xalign=0, css_classes=["moriko-title"])
        chips = Gtk.Box(spacing=6)
        self.subtitle = Gtk.Label(css_classes=["moriko-chip"])
        self.mood = Gtk.Label(css_classes=["moriko-chip"])
        chips.append(self.subtitle)
        chips.append(self.mood)
        titles.append(self.title)
        titles.append(chips)
        top.append(titles)
        album_box = Gtk.Box(spacing=6)
        album_box.append(self._icon("egg", 16))
        album_box.append(Gtk.Label(label=self.t("action.album_short")))
        album = Gtk.Button(child=album_box, tooltip_text=self.t("action.album"),
                           css_classes=["moriko-pill"], valign=Gtk.Align.START)
        album.connect("clicked", lambda *_: self._show_album())
        top.append(album)
        gear = self._round_button("gear", self.t("settings.title"))
        gear.connect("clicked", lambda *_: self.stack.set_visible_child_name("settings"))
        top.append(gear)
        close = self._round_button("close", self.t("action.close"))
        close.connect("clicked", lambda *_: self.win.close())
        top.append(close)
        side.append(Gtk.WindowHandle(child=top))

        self.message = Gtk.Label(xalign=0, wrap=True,
                                 css_classes=["moriko-message", "moriko-dim"])
        side.append(self.message)

        self.needs_card = Gtk.Grid(column_spacing=10, row_spacing=6, css_classes=["moriko-card"])
        self.need_widgets = {}
        for row, key in enumerate(vm.NEED_ICONS):
            icon = self._icon(vm.NEED_ICONS[key], 16)
            label = Gtk.Label(xalign=0, width_chars=9, css_classes=["moriko-need-label"])
            bar = Gtk.LevelBar(min_value=0, max_value=100, hexpand=True, valign=Gtk.Align.CENTER,
                               css_classes=["candy", NEED_COLORS[key]])
            for name in ("low", "high", "full"):
                bar.remove_offset_value(name)
            for col, w in enumerate((icon, label, bar)):
                self.needs_card.attach(w, col, row, 1, 1)
            self.need_widgets[key] = (label, bar)
        side.append(self.needs_card)

        side.append(Gtk.Box(vexpand=True))
        self.actions_box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        side.append(self.actions_box)
        self.details = Gtk.Label(xalign=0.5, css_classes=["moriko-foot", "moriko-dim"])
        side.append(self.details)
        page.append(side)
        return page

    def _build_album(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=20,
                      margin_end=20, margin_top=16, margin_bottom=16)
        top = Gtk.Box(spacing=10)
        back = self._round_button("back", self.t("action.back"))
        back.connect("clicked", lambda *_: self.stack.set_visible_child_name("main"))
        top.append(back)
        top.append(Gtk.Label(label=self.t("panel.collection"), xalign=0,
                             css_classes=["moriko-heading"]))
        self.collection_count = Gtk.Label(css_classes=["moriko-chip"], valign=Gtk.Align.CENTER)
        top.append(self.collection_count)
        box.append(Gtk.WindowHandle(child=top))
        # tutto il resto scorre: una riga per linea evolutiva, poi tesoretti e storia
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_end=8)
        self.collection_box = Gtk.Grid(column_spacing=10, row_spacing=10,
                                       column_homogeneous=True, halign=Gtk.Align.FILL)
        inner.append(self.collection_box)
        inner.append(Gtk.Label(label=self.t("panel.treasures"), xalign=0,
                               css_classes=["moriko-need-label"]))
        self.treasure_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                                        max_children_per_line=6, column_spacing=6,
                                        row_spacing=6, valign=Gtk.Align.START)
        inner.append(self.treasure_box)
        inner.append(Gtk.Label(label=self.t("panel.history"), xalign=0,
                               css_classes=["moriko-need-label"]))
        self.album_list = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                                      max_children_per_line=2, min_children_per_line=2,
                                      column_spacing=10, row_spacing=10, homogeneous=True,
                                      valign=Gtk.Align.START)
        inner.append(self.album_list)
        scroll = Gtk.ScrolledWindow(child=inner, vexpand=True,
                                    hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    css_classes=["moriko-scroll"])
        box.append(scroll)
        return box

    def _build_settings(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=20,
                      margin_end=20, margin_top=16, margin_bottom=16)
        top = Gtk.Box(spacing=10)
        back = self._round_button("back", self.t("action.back"))
        back.connect("clicked", lambda *_: self.stack.set_visible_child_name("main"))
        top.append(back)
        top.append(Gtk.Label(label=self.t("settings.title"), xalign=0,
                             css_classes=["moriko-heading"]))
        box.append(Gtk.WindowHandle(child=top))
        cols = Gtk.Box(spacing=12, homogeneous=True, margin_end=6)
        columns = [Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12) for _ in range(2)]
        for col in columns:
            cols.append(col)
        for i, (title, fields) in enumerate(st.SECTIONS):
            columns[i % 2].append(self._settings_card(title, fields))
        box.append(Gtk.ScrolledWindow(child=cols, vexpand=True, css_classes=["moriko-scroll"],
                                      hscrollbar_policy=Gtk.PolicyType.NEVER))
        return box

    def _monitors(self) -> tuple[str, ...]:
        mons = Gdk.Display.get_default().get_monitors()
        return tuple(mons.get_item(i).get_connector() or ""
                     for i in range(mons.get_n_items()))

    def _settings_card(self, title: str, fields) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                       css_classes=["moriko-card"])
        card.append(Gtk.Label(label=self.t(title), xalign=0, css_classes=["moriko-card-title"]))
        for f in fields:
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Label(label=self.t(f.label), xalign=0, hexpand=True, wrap=True,
                                 css_classes=["moriko-setting"]))
            if f.key == st.AUTOSTART:
                current = autostart.is_enabled()
            elif f.key == st.VACATION:
                current = bool((self.status or {}).get("away"))
            elif f.key == st.BACKUP:
                current = None
            else:
                current = st.get(self.cfg, f.key)
            if f.key == st.VACATION:
                row.append(self._toggle(current, self._vacation))
            elif f.kind == "buttons":
                card.append(row)
                row = None
                card.append(self._backup_buttons())
            elif f.kind == "switch":
                w = self._toggle(bool(current), lambda on, k=f.key: self._save(k, on))
                row.append(w)
            else:
                options = st.choices(f.key, current, self.t, self._monitors())
                make = self._segments if f.kind == "segment" else self._picker
                w = make(options, current, lambda v, k=f.key: self._save(k, v))
                # voci a pillole: etichetta sopra, pillole sotto a tutta larghezza
                if f.kind == "segment":
                    card.append(row)
                    row = None
                    card.append(w)
                else:
                    row.append(w)
            if row is not None:
                card.append(row)
            hint = self.t(f.hint) if f.hint else ""
            if f.key == st.AUTOSTART and autostart.compositor_needs_manual_setup():
                hint = self.t("settings.autostart_manual", command=autostart.command())
            if hint:
                card.append(Gtk.Label(label=hint, xalign=0, wrap=True, max_width_chars=36,
                                      css_classes=["moriko-hint", "moriko-dim"]))
        return card

    def _round_button(self, kind: str, tooltip: str) -> Gtk.Button:
        """Pulsantino tondo con un'icona disegnata (gear, close, back): nitida e centrata
        con qualunque font, del colore del testo del pulsante."""
        area = Gtk.DrawingArea(content_width=18, content_height=18,
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        area.set_draw_func(lambda a, cr, w, h: draw_round_icon(cr, kind, w, h, a.get_color()))
        b = Gtk.Button(child=area, tooltip_text=tooltip, css_classes=["moriko-round"],
                       valign=Gtk.Align.START)
        b.set_size_request(36, 36)
        return b

    # --- controlli delle impostazioni: disegnati da Moriko, uguali su ogni sistema ----

    def _segments(self, options, current, on_pick) -> Gtk.Widget:
        """Pillole a scelta singola, per poche opzioni brevi."""
        box = Gtk.Box(css_classes=["moriko-seg"], homogeneous=True, hexpand=True)
        buttons = []
        for value, label in options:
            b = Gtk.Button(label=label, css_classes=["seg"] + (["on"] if value == current else []))

            def pick(_b, v=value, me=b):
                if "on" in me.get_css_classes():
                    return
                for other in buttons:
                    other.remove_css_class("on")
                me.add_css_class("on")
                on_pick(v)
            b.connect("clicked", pick)
            buttons.append(b)
            box.append(b)
        return box

    def _picker(self, options, current, on_pick) -> Gtk.Widget:
        """Una pillola con la scelta attuale: si apre un elenco nello stile del bosco."""
        label = dict(options).get(current, str(current))
        inner = Gtk.Box(spacing=6)
        text = Gtk.Label(label=label)
        inner.append(text)
        inner.append(Gtk.Label(label="▾", css_classes=["moriko-dim"]))
        button = Gtk.Button(child=inner, css_classes=["moriko-picker"], valign=Gtk.Align.CENTER)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pop = Gtk.Popover(css_classes=["moriko-pop"], has_arrow=False)
        scroll = Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=True, max_content_height=260,
                                    propagate_natural_width=True, css_classes=["moriko-scroll"])
        pop.set_child(scroll)
        pop.set_parent(button)
        self._setting_pops.append(pop)
        chosen = None
        for value, lab in options:
            r = Gtk.Button(css_classes=["moriko-row"] + (["on"] if value == current else []))
            r.set_child(Gtk.Label(label=lab, xalign=0, css_classes=["candy-label"]))

            def pick(_b, v=value, lab=lab):
                pop.popdown()
                if v != current:
                    text.set_label(lab)
                    on_pick(v)
            r.connect("clicked", pick)
            rows.append(r)
            if value == current:
                chosen = r

        def opened(*_):
            pop.popup()
            if chosen is not None:              # negli elenchi lunghi si parte dalla scelta attuale
                GLib.idle_add(lambda: chosen.grab_focus() and False)
        button.connect("clicked", opened)
        return button

    def _toggle(self, on: bool, on_change) -> Gtk.Widget:
        """Interruttore a caramella."""
        knob = Gtk.Box(css_classes=["moriko-knob"], halign=Gtk.Align.END if on else Gtk.Align.START,
                       hexpand=True)
        b = Gtk.Button(child=knob, css_classes=["moriko-toggle"] + (["on"] if on else []),
                       valign=Gtk.Align.CENTER, halign=Gtk.Align.END, hexpand=False)
        b.set_size_request(48, 26)

        def flip(_b):
            now_on = "on" not in b.get_css_classes()
            (b.add_css_class if now_on else b.remove_css_class)("on")
            knob.set_halign(Gtk.Align.END if now_on else Gtk.Align.START)
            on_change(now_on)
        b.connect("clicked", flip)
        return b

    def _save(self, key: str, value) -> None:
        """Salva subito una scelta: il palco la applica da solo, l'app si aggiorna."""
        other = {"sleep.start": "sleep.end", "sleep.end": "sleep.start"}.get(key)
        if other and value == st.get(self.cfg, other):        # dormirebbe zero ore
            self._toast(self.t("settings.same_times"))
            GLib.idle_add(self._reload_settings)
            return
        try:
            if key == st.AUTOSTART:
                autostart.set_enabled(bool(value))
            else:
                self.cfg = config_mod.set_values({key: value})
        except MorikoError as err:
            self._toast(self.t(f"error.{err.code}", **err.values))
            GLib.idle_add(self._reload_settings)          # rimette i valori salvati
            return
        if st.needs_rebuild(key):
            GLib.idle_add(self._replace)
            return
        self.moriko = App(cfg=self.cfg)
        self.watcher.moriko = self.moriko
        self.view = None
        self._actions_key = None
        self.watcher.refresh()
        self._toast(self.t("settings.saved"))

    # --- vacanza e copie -------------------------------------------------------

    def _vacation(self, on: bool) -> None:
        command = ("vacation", "on" if on else "off")
        try:
            vm.dispatch(self.moriko, command)
            self._toast(vm.result_message(command, None, self.t))
        except MorikoError as err:
            self._toast(self.t(f"error.{err.code}", **err.values))
            GLib.idle_add(self._reload_settings)
        self.watcher.refresh()

    def _backup_buttons(self) -> Gtk.Widget:
        box = Gtk.Box(spacing=8, homogeneous=True)
        for label, handler in ((self.t("settings.backup_save"), self._backup_save),
                               (self.t("settings.backup_restore"), self._backup_restore)):
            b = Gtk.Button(child=Gtk.Label(label=label), css_classes=["moriko-picker"])
            b.connect("clicked", lambda *_, h=handler: h())
            box.append(b)
        return box

    def _backup_save(self) -> None:
        name = time.strftime("moriko-%Y-%m-%d.json")
        dlg = Gtk.FileDialog(title=self.t("settings.backup_save"), initial_name=name)

        def done(d, res):
            try:
                path = d.save_finish(res).get_path()
            except GLib.Error:
                return                                    # annullato
            try:
                self.moriko.backup(path, overwrite=True)  # la finestra ha già chiesto conferma
                self._toast(self.t("ok.backup_short"))
            except MorikoError as err:
                self._toast(self.t(f"error.{err.code}", **err.values))
        dlg.save(self.win, None, done)

    def _backup_restore(self) -> None:
        dlg = Gtk.FileDialog(title=self.t("settings.backup_restore"))

        def picked(d, res):
            try:
                path = d.open_finish(res).get_path()
            except GLib.Error:
                return
            st_ = self.status or {}
            if st_.get("phase") not in (None, "none", "gone"):    # c'è uno spiritello: conferma
                ask = Gtk.AlertDialog(message=self.t("settings.restore_confirm"),
                                      detail=self.t("settings.restore_detail"),
                                      buttons=[self.t("action.cancel"),
                                               self.t("settings.backup_restore")],
                                      cancel_button=0, default_button=0)
                ask.choose(self.win, None,
                           lambda a, r: a.choose_finish(r) == 1 and self._do_restore(path))
            else:
                self._do_restore(path)
        dlg.open(self.win, None, picked)

    def _do_restore(self, path: str) -> None:
        try:
            self.moriko.restore(path, replace=True)
            self._toast(self.t("ok.restore"))
        except MorikoError as err:
            self._toast(self.t(f"error.{err.code}", **err.values))
        self.view = None
        self._actions_key = None
        self.watcher.refresh()

    def _reload_settings(self) -> bool:
        for pop in self._setting_pops:
            pop.popdown()
            pop.unparent()
        self._setting_pops = []
        old = self.stack.get_child_by_name("settings")
        showing = self.stack.get_visible_child() is old
        new = self._build_settings()
        self.stack.add_named(new, None)
        if showing:
            self.stack.set_visible_child(new)
        self.stack.remove(old)
        new_page = self.stack.get_page(new)
        new_page.set_name("settings")
        return False

    def _replace(self) -> bool:
        """Lingua o tema cambiati: l'app si ridisegna da capo, sulla stessa pagina."""
        self.alive = False
        self.watcher.stop()
        new = Panel(self.gtk_app, self.cfg, page="settings", on_replace=self.on_replace)
        if self.on_replace is not None:
            self.on_replace(new)
        new._toast(new.t("settings.saved"))
        self.win.destroy()
        return False

    # --- aggiornamento ---------------------------------------------------------

    def _on_status(self, status: dict) -> None:
        away = bool(status.get("away"))
        if away != bool((self.status or {}).get("away")) and \
                self.stack.get_child_by_name("settings") is not None:
            GLib.idle_add(self._reload_settings)       # l'interruttore della vacanza segue lo stato
        self.status = status
        view = vm.build(status, self.t, self.cfg, time.time())
        if view == self.view:
            return
        self.view = view
        self.title.set_label(view.title)
        self.subtitle.set_label(view.subtitle)
        self.mood.set_label(view.mood)
        self.mood.set_visible(bool(view.mood))
        shown_sky = st.theme_sky(self.cfg["app"]["theme"], view.sky)
        if st.dark_app(self.cfg["app"]["theme"], view.sky):
            self.win.add_css_class("dark")
        else:
            self.win.remove_css_class("dark")
        for sky in ("day", "dusk", "night", "dark"):
            if sky == shown_sky:
                self.screen.add_css_class(sky)
            else:
                self.screen.remove_css_class(sky)
        self.bubble_text.set_label(view.bubble)
        self._set_icon(self.bubble_icon, view.bubble_icon, 16)
        self.bubble_icon.set_visible(bool(view.bubble_icon))
        self.message.set_label(view.message)
        self.message.set_visible(bool(view.message))
        self.needs_card.set_visible(bool(view.needs))
        for need in view.needs:
            label, bar = self.need_widgets[need.id]
            label.set_label(need.label)
            bar.set_value(need.value)
            bar.set_tooltip_text(f"{need.label}: {need.value}")
            for level in ("low", "critical"):
                if need.level == level:
                    bar.add_css_class(level)
                else:
                    bar.remove_css_class(level)
        self.details.set_label("   ".join(f"{k}: {v}" for k, v in view.details))
        self.details.set_visible(bool(view.details))
        self._render_actions(view)
        if view.news_id and view.news_id != self._news_shown:   # evoluzione: una volta sola
            self._news_shown = view.news_id
            self._toast(view.news)

    def _render_actions(self, view: vm.View) -> None:
        if view.actions == self._actions_key:
            return
        self._actions_key = view.actions
        for pop in self._popovers:        # prima si chiude, poi si stacca: niente avvisi GTK
            pop.popdown()
            pop.unparent()
        self._popovers = []
        while (child := self.actions_box.get_first_child()) is not None:
            self.actions_box.remove(child)
        for a in view.actions:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            button = Gtk.Button(child=self._icon(a.icon, 32), halign=Gtk.Align.CENTER,
                                css_classes=["candy", ACTION_COLORS.get(a.id, "pink")])
            if a.highlight:
                button.add_css_class("urgent")
            button.set_sensitive(a.enabled)
            button.set_tooltip_text(a.hint or a.label)
            if a.children:                    # gruppo: apre le sue scelte
                pop = self._group_popover(a)
                pop.set_parent(button)
                self._popovers.append(pop)
                button.connect("clicked", lambda _b, p=pop: p.popup())
            else:
                button.connect("clicked", lambda _b, c=a.command: self._run(c))
            col.append(button)
            col.append(Gtk.Label(label=a.label, wrap=True, max_width_chars=9,
                                 justify=Gtk.Justification.CENTER, css_classes=["candy-label"]))
            self.actions_box.append(col)

    def _set_icon(self, img: PixelImage, name: str, size: int) -> None:
        """Mostra in `img` un'icona del menu, un oggetto o un personaggio ("char:forma/anim")."""
        if not name:
            return
        if name.startswith("char:"):
            form, _, anim_name = name[5:].partition("/")
            a = self.sprites.anim(form, anim_name)
            img.scale = max(1, size // a.height)
            img.show_frame(a.path, 0, a.frames, a.width, a.height)
        elif name.startswith("obj:") and name[4:] in self.sprites.objects:
            obj = self.sprites.objects[name[4:]]
            img.scale = max(1, size // obj.height)
            img.show_frame(obj.path, 0, obj.frames, obj.width, obj.height)
        elif name not in self.sprites.icons and name in vm.ICON_FALLBACK:
            self._set_icon(img, vm.ICON_FALLBACK[name], size)
            return
        else:
            img.scale = max(1, size // 16)
            img.show_icon(self.sprites.icons.get(name) or self.sprites.icons["clean"])
        img.queue_resize()

    def _icon(self, name: str, size: int = 16) -> PixelImage:
        img = PixelImage(scale=1)
        self._set_icon(img, name, size)
        return img

    def _group_popover(self, group: vm.Action) -> Gtk.Popover:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pop = Gtk.Popover(child=box, css_classes=["moriko-pop"], has_arrow=False)
        for child in group.children:
            row = Gtk.Box(spacing=10)
            row.append(self._icon(child.icon, 32))
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            texts.append(Gtk.Label(label=child.label, xalign=0, css_classes=["candy-label"]))
            if child.hint and not child.enabled:
                texts.append(Gtk.Label(label=child.hint, xalign=0, wrap=True,
                                       max_width_chars=26, css_classes=["moriko-dim"]))
            row.append(texts)
            b = Gtk.Button(child=row, css_classes=["moriko-row"], sensitive=child.enabled)
            if child.highlight:
                b.add_css_class("suggested")

            def go(_b, c=child.command):
                pop.popdown()
                self._run(c)
            b.connect("clicked", go)
            box.append(b)
        return pop

    def _animate(self) -> bool:
        if not self.alive:
            return False
        view = self.view
        if view is None or view.form is None:
            return True
        key = (view.form, view.animation)
        now = time.monotonic()
        if key != self._anim_key:
            self._anim_key, self._anim_start = key, now
        anim = self.sprites.anim(*key)
        self.portrait.show_frame(anim.path, anim.frame_at(now - self._anim_start), anim.frames,
                                 anim.width, anim.height)
        self._update_scene(now)
        return True

    def _update_scene(self, now: float) -> None:
        """Paesaggio della linea, della stagione e dell'ora; orticello sul prato a destra."""
        view, sp = self.view, self.sprites
        if view is None or not sp.backgrounds:
            return
        shown = st.theme_sky(self.cfg["app"]["theme"], view.sky)
        moment = "night" if shown == "dark" else shown
        bg = sp.background(view.line, view.season, moment)
        items = []
        bw, ground = sp.bg_size[0], sp.ground_y
        plant = sp.objects.get(f"plant_{view.plant}") if view.plant else None
        if plant is not None:
            px, py = bw - plant.width - 4, ground + 2 - plant.height
            items.append((texture(plant.path), plant.frame_at(now), plant.frames,
                          plant.width, plant.height, px, py))
            dry = sp.objects.get("plant_thirsty")
            if view.thirsty and dry is not None:
                items.append((texture(dry.path), 0, dry.frames, dry.width, dry.height, px, py))
            can = sp.objects.get("watering_can")
            if view.watering and can is not None:
                items.append((texture(can.path), can.frame_at(now), can.frames, can.width,
                              can.height, px - can.width // 2, py - can.height // 2))
        self.backdrop.set_scene(bg, sp.bg_size, items, 0.35 if shown == "dark" else 0.0)

    # --- azioni ---------------------------------------------------------------

    def _run(self, command) -> None:
        try:
            result = vm.dispatch(self.moriko, command)
            self._toast(vm.result_message(command, result, self.t))
        except MorikoError as err:
            self._toast(self.t(f"error.{err.code}", **err.values))
        self.watcher.refresh()

    def _toast(self, text: str) -> None:
        self._toast_id += 1
        my_id = self._toast_id
        self.toast.set_label(text)
        main = self.stack.get_visible_child_name() == "main"
        # pagina principale: nello spazio libero a destra; altre pagine: in basso al centro
        self.toast_revealer.set_halign(Gtk.Align.END if main else Gtk.Align.CENTER)
        self.toast_revealer.set_margin_bottom(150 if main else 14)
        self.toast_revealer.set_reveal_child(True)

        def hide():
            if self._toast_id == my_id:
                self.toast_revealer.set_reveal_child(False)
            return False
        GLib.timeout_add_seconds(TOAST_SECONDS, hide)

    def _show_album(self) -> None:
        try:
            entries, _ = self.moriko.album()
        except MorikoError as err:
            self._toast(self.t(f"error.{err.code}", **err.values))
            return
        # collezione: le forme viste a colori, le altre come sagome misteriose
        while (child := self.collection_box.get_first_child()) is not None:
            self.collection_box.remove(child)
        slots = vm.collection(entries, self.status, self.t)
        rows: dict[str, int] = {}
        cols: dict[str, int] = {}
        for form, name, seen in slots:
            line = lines_mod.line_of(form) or ""
            row = rows.setdefault(line, len(rows))           # una riga per linea
            col = cols[line] = cols.get(line, -1) + 1
            slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                           css_classes=["moriko-slot"] + (["seen"] if seen else []))
            img = PixelImage(scale=2)
            idle = self.sprites.anim(form, "idle")
            img.show_frame(idle.path, 0, idle.frames, idle.width, idle.height)
            img.silhouette = not seen
            slot.append(img)
            slot.append(Gtk.Label(label=name))
            self.collection_box.attach(slot, col, row, 1, 1)
        self.collection_count.set_label(self.t("panel.collection_count",
                                               seen=sum(1 for *_, s in slots if s),
                                               total=len(slots)))
        # storia: i tuoi spiritelli, dal più recente
        while (child := self.album_list.get_first_child()) is not None:   # GTK < 4.12
            self.album_list.remove(child)
        try:
            counts = self.moriko.treasures()
        except MorikoError:
            counts = {}
        found = [(k, v) for k, v in counts.items() if v]
        while (child := self.treasure_box.get_first_child()) is not None:
            self.treasure_box.remove(child)
        for kind, n in found:
            chip = Gtk.Box(spacing=6, css_classes=["moriko-chip"])
            if f"treasure_{kind}" in self.sprites.objects:       # lo sprite del tesoretto
                img = PixelImage(scale=2)
                self._set_icon(img, f"obj:treasure_{kind}", 24)
                chip.append(img)
                text = f"{self.t('treasure.' + kind)} × {n}"
            else:                                                # sprite vecchi: l'emoji
                text = f"{vm.TREASURE_EMOJI[kind]} {self.t('treasure.' + kind)} × {n}"
            chip.append(Gtk.Label(label=text))
            self.treasure_box.append(chip)
        if not found:
            self.treasure_box.append(Gtk.Label(label=self.t("treasures.empty"), xalign=0,
                                               wrap=True, css_classes=["moriko-dim"]))
        rows = vm.album_rows(entries, self.t)
        if not rows:
            self.album_list.append(Gtk.Label(label=self.t("album.empty"), xalign=0,
                                             css_classes=["moriko-dim"]))
        for form, title, desc in rows:
            row = Gtk.Box(spacing=10, css_classes=["moriko-album-card"])
            img = PixelImage(scale=1)
            idle = self.sprites.anim(form, "idle")
            img.show_frame(idle.path, 0, idle.frames, idle.width, idle.height)
            row.append(img)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            texts.append(Gtk.Label(label=title, xalign=0, css_classes=["moriko-album-title"]))
            texts.append(Gtk.Label(label=desc, xalign=0, wrap=True, max_width_chars=28,
                                   css_classes=["moriko-dim"]))
            row.append(texts)
            self.album_list.append(row)
        self.stack.set_visible_child_name("album")


def run(cfg: dict) -> int:
    if os.environ.get("MORIKO_NO_DISPLAY") == "1":   # impostata dai test: mai finestre vere
        raise RuntimeError("MORIKO_NO_DISPLAY is set: refusing to open a window")
    gtk_app = Gtk.Application(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    holder: dict = {}
    GLib.set_prgname(APP_ID)          # su X11 diventa la classe della finestra (icona, menu)

    def activate(app: Gtk.Application) -> None:
        if "panel" in holder:             # già aperta: la riporta davanti
            holder["panel"].win.present()
            return
        try:
            holder["panel"] = Panel(app, cfg, on_replace=lambda p: holder.update(panel=p))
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
