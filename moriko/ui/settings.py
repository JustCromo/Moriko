"""Le voci della pagina Impostazioni: cosa si può scegliere e con quali valori.

Logica pura (niente GTK): la pagina dell'app le disegna, i test controllano che ogni scelta
sia un valore valido per la configurazione e che ogni etichetta abbia un testo.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import ACCENTS, LANGUAGES, PACES, THEMES

AUTOSTART = "autostart"          # non è nel file di configurazione: è un file XDG autostart
VACATION = "vacation"            # stato dello spiritello: lo affidi alla baby-sitter del bosco
BACKUP = "backup"                # due pulsanti: salva una copia / ripristina
NOT_CONFIG = (AUTOSTART, VACATION, BACKUP)

# Nome di ogni lingua scritto in quella lingua: chi non capisce la lingua attuale la ritrova
LANGUAGE_NAMES = {"it": "Italiano", "en": "English (US)", "es": "Español", "fr": "Français",
                  "de": "Deutsch"}
LANGUAGE_FLAGS = {"it": "🇮🇹", "en": "🇺🇸", "es": "🇪🇸", "fr": "🇫🇷", "de": "🇩🇪", "auto": "🌐"}
SCALES = (2, 3, 4, 5, 6)
SPEEDS = ((8, "settings.speed_slow"), (14, "settings.speed_normal"),
          (24, "settings.speed_fast"))
MARGINS = (0, 8, 24, 48, 90, 140)
NAP_MINUTES = (15, 20, 30, 45, 60)


@dataclass(frozen=True)
class Field:
    key: str                     # chiave puntata della configurazione (o AUTOSTART)
    label: str                   # chiave del testo
    kind: str                    # "segment" (pillole), "choice" (menu), "switch" o "buttons"
    hint: str = ""


SECTIONS: tuple[tuple[str, tuple[Field, ...]], ...] = (
    ("settings.general", (
        Field("language", "settings.language", "choice"),
        Field("pace", "settings.pace", "segment", "settings.pace_hint"),
        Field("app.theme", "settings.theme", "segment"),
        Field("app.accent", "settings.accent", "segment"),
    )),
    ("settings.desktop", (
        Field("stage.scale", "settings.scale", "segment"),
        Field("stage.walk_speed", "settings.speed", "segment"),
        Field("stage.layer", "settings.layer", "segment"),
        Field("stage.bottom_margin", "settings.margin", "choice", "settings.margin_hint"),
        Field("stage.monitor", "settings.monitor", "choice"),
    )),
    ("settings.sleep", (
        Field("sleep.start", "settings.sleep_start", "choice"),
        Field("sleep.end", "settings.sleep_end", "choice"),
        Field("nap.minutes", "settings.nap", "choice"),
    )),
    ("settings.reactions", (
        Field("reactions.music", "settings.music", "switch"),
        Field("reactions.fullscreen", "settings.fullscreen", "switch"),
    )),
    ("settings.notifications", (
        Field("notify.enabled", "settings.notify", "switch"),
        Field("notify.quiet_start", "settings.quiet_start", "choice"),
        Field("notify.quiet_end", "settings.quiet_end", "choice"),
    )),
    ("settings.spirit", (
        Field(VACATION, "settings.vacation", "switch", "settings.vacation_hint"),
        Field(BACKUP, "settings.backup", "buttons", "settings.backup_hint"),
    )),
    ("settings.startup", (
        Field(AUTOSTART, "settings.autostart", "switch", "settings.autostart_hint"),
    )),
)


def get(cfg: dict, key: str):
    node = cfg
    for part in key.split("."):
        node = node[part]
    return node


def _times() -> list[str]:
    return [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]


def choices(key: str, current, t, monitors: tuple[str, ...] = ()) -> list[tuple[object, str]]:
    """[(valore, etichetta)] per una voce a scelta; il valore attuale c'è sempre, anche se
    scritto a mano nel file con un valore fuori dall'elenco."""
    if key == "language":
        out = [("auto", f"{LANGUAGE_FLAGS['auto']}  {t('settings.language_auto')}")] + \
              [(c, f"{LANGUAGE_FLAGS[c]}  {LANGUAGE_NAMES[c]}") for c in LANGUAGES]
    elif key == "pace":
        out = [(p, t(f"settings.pace_{p}")) for p in PACES]
    elif key == "app.theme":
        out = [(th, t(f"settings.theme_{th}")) for th in THEMES]
    elif key == "app.accent":
        dots = {"pink": "🌸", "mint": "🍃", "lavender": "🪻"}
        out = [(a, f"{dots[a]} {t(f'settings.accent_{a}')}") for a in ACCENTS]
    elif key == "stage.scale":
        out = [(n, f"{n}×") for n in SCALES]
    elif key == "stage.walk_speed":
        out = [(v, t(label)) for v, label in SPEEDS]
    elif key == "stage.layer":
        out = [("bottom", t("settings.layer_bottom")), ("top", t("settings.layer_top"))]
    elif key == "stage.bottom_margin":
        out = [(n, f"{n} px") for n in MARGINS]
    elif key == "stage.monitor":
        out = [("", t("settings.monitor_auto"))] + [(m, m) for m in monitors if m]
    elif key in ("sleep.start", "sleep.end", "notify.quiet_start", "notify.quiet_end"):
        out = [(v, v) for v in _times()]
    elif key == "nap.minutes":
        out = [(n, f"{n} {t('unit.minutes')}") for n in NAP_MINUTES]
    else:
        raise KeyError(key)
    if current not in [v for v, _ in out]:
        label = str(current)
        if key == "stage.bottom_margin":
            label = f"{current} px"
        elif key == "nap.minutes":
            label = f"{current:g} {t('unit.minutes')}"
        elif key == "stage.walk_speed":
            label = f"{current:g}"
        out.append((current, label))
    return out


def needs_rebuild(key: str) -> bool:
    """Cambiare lingua o tema ridisegna tutta l'app."""
    return key in ("language", "app.theme", "app.accent")


def dark_app(theme: str, sky: str) -> bool:
    """Tema scuro per tutta l'app: sempre con "dark", di notte con "auto"."""
    return theme == "dark" or (theme == "auto" and sky in ("night", "dark"))


def theme_sky(theme: str, sky: str) -> str:
    """Il cielo dello schermo dell'app secondo il tema scelto."""
    if theme == "light":
        return "day"
    if theme == "dark":
        return "dark" if sky == "dark" else "night"
    return sky
