"""Configurazione: valori predefiniti del pacchetto + file utente opzionale, validati."""

from __future__ import annotations

import copy
import json
import math
import os
import re
import tomllib
from importlib import resources
from pathlib import Path

from .errors import MorikoError

MAX_CONFIG_BYTES = 64 * 1024
LANGUAGES = ("it", "en", "es", "fr", "de")
PACES = {"relaxed": 0.6, "normal": 1.0, "demanding": 1.5}   # moltiplica il calo dei bisogni
THEMES = ("auto", "light", "dark")
ACCENTS = ("pink", "mint", "lavender")
TREASURES = {"pebble": 30, "feather": 25, "flower": 20, "pinecone": 15, "clover": 7,
             "crystal": 3}                      # tipo: quanto è comune
FOODS = ("berry", "acorn", "dew")
GAMES = ("ball", "catch", "guess")
SIDES = ("left", "right")

# Intervalli ammessi (min, max) per i valori numerici; il resto usa 0..1_000_000.
_RANGES: dict[str, tuple[float, float]] = {
    "time.tick_seconds": (1, 3600),
    "time.egg_minutes": (0.1, 10_000),
    "time.egg_wobble_minutes": (0, 10_000),
    "time.baby_days": (0.001, 365),
    "time.teen_days": (0.001, 365),
    "time.adult_days": (0.001, 365),
    "time.mature_days": (0.001, 365),
    "sleep.satiety_factor": (0, 10),
    "sleep.happiness_factor": (0, 10),
    "sleep.hygiene_factor": (0, 10),
    "needs.low": (0, 100),
    "needs.critical": (0, 100),
    "health.sick_below": (0, 100),
    "feeding.full": (0, 100),
    "bath.hygiene": (0, 100),
    "poop.max": (0, 50),
    "pet.spam_clicks": (2, 100),
    "care.great_max": (0, 100_000),
    "play.min_energy": (0, 100),
    "nap.minutes": (1, 240),
    "nap.energy": (0, 100),
    "nap.max_energy": (1, 100),
    "play.max_happiness_per_hour": (0, 100),
    "play.guess_rounds": (1, 50),
    "play.acorn_points": (1, 100),
    "care.good_max": (0, 100_000),
    "stage.scale": (1, 8),
    "stage.bottom_margin": (0, 4000),
    "stage.side_margin": (0, 4000),
    "stage.walk_speed": (1, 200),
    "stage.poll_seconds": (0.5, 60),
    "notify.repeat_hours": (0.25, 48),
    "garden.grow_days": (0.01, 60),
    "garden.water_hours": (0.1, 240),
    "treasures.per_day": (0, 24),
    "seasons.days": (1, 365),
    "favorite.happiness": (0, 100),
    "story.happiness": (0, 100),
    "garden.happiness": (0, 100),
    "garden.harvest_happiness": (0, 100),
}
_INTEGER_KEYS = {"poop.max", "pet.spam_clicks", "play.guess_rounds", "play.acorn_points", "care.great_max", "care.good_max", "seasons.days",
                 "health.poops_bad", "stage.scale", "stage.bottom_margin", "stage.side_margin",
                 }
STAGE_MODES = ("auto", "layer", "x11")
STAGE_LAYERS = ("background", "bottom", "top")
_DEFAULT_RANGE = (0, 1_000_000)
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(base) / "moriko" / "config.toml"


def load_defaults() -> dict:
    text = resources.files("moriko").joinpath("defaults.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)


def system_language(env=os.environ) -> str:
    """La lingua del sistema se Moriko la conosce, altrimenti l'inglese."""
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for part in env.get(key, "").split(":"):
            code = part[:2].lower()
            if code in LANGUAGES:
                return code
            if part and key != "LANGUAGE":
                return "en"
    return "en"


def load(path: Path | None = None) -> dict:
    """Carica i predefiniti, sovrappone il file utente se esiste, valida tutto."""
    cfg = load_defaults()
    path = config_path() if path is None else path
    if path.exists():
        user = _read_user_file(path)
        _merge(cfg, user, path, "")
    validate(cfg, path)
    return cfg


def _read_user_file(path: Path) -> dict:
    try:
        if not path.is_file():
            raise MorikoError("config_invalid", path=str(path), detail="not a file")
        if path.stat().st_size > MAX_CONFIG_BYTES:
            raise MorikoError("config_invalid", path=str(path), detail="file too large")
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise MorikoError("config_invalid", path=str(path), detail=str(exc)) from None
    except OSError as exc:
        raise MorikoError("config_invalid", path=str(path), detail=exc.strerror or str(exc)) from None


# Chiavi rinominate quando sono arrivate le altre linee: i file vecchi valgono ancora.
_OLD_KEYS = {"time.mokko_days": "baby_days", "time.mokkun_days": "teen_days",
             "weight.mokko": "baby", "weight.mokkun": "teen",
             "care.hotaruppi_max": "great_max", "care.kinopon_max": "good_max"}
_OLD_ADULTS = {"hotaruppi": "great", "kinopon": "normal", "karepachi": "neglected"}


def _merge(base: dict, user: dict, path: Path, prefix: str) -> None:
    for key, value in user.items():
        dotted = f"{prefix}{key}"
        if dotted in _OLD_KEYS:
            key = _OLD_KEYS[dotted]
        elif prefix.startswith("evolution.") and key in _OLD_ADULTS:
            key = _OLD_ADULTS[key]
        if key in user and key != dotted.rsplit(".", 1)[-1]:
            raise MorikoError("config_bad_value", path=str(path), key=dotted)   # vecchio e nuovo insieme
        if key not in base:
            raise MorikoError("config_unknown_key", path=str(path), key=dotted)
        if isinstance(base[key], dict):
            if not isinstance(value, dict):
                raise MorikoError("config_bad_value", path=str(path), key=dotted)
            _merge(base[key], value, path, dotted + ".")
        else:
            base[key] = copy.deepcopy(value)


def validate(cfg: dict, path: Path) -> None:
    defaults = load_defaults()

    def bad(key: str) -> MorikoError:
        return MorikoError("config_bad_value", path=str(path), key=key)

    def walk(cur: dict, ref: dict, prefix: str) -> None:
        for key, refval in ref.items():
            dotted = f"{prefix}{key}"
            val = cur.get(key)
            if isinstance(refval, dict):
                if not isinstance(val, dict):
                    raise bad(dotted)
                walk(val, refval, dotted + ".")
            elif isinstance(refval, str):
                if not isinstance(val, str):
                    raise bad(dotted)
            elif isinstance(refval, bool):       # interruttori: solo true o false
                if not isinstance(val, bool):
                    raise bad(dotted)
            else:  # numero
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise bad(dotted)
                if not math.isfinite(val):
                    raise bad(dotted)
                if dotted in _INTEGER_KEYS and val != int(val):
                    raise bad(dotted)
                lo, hi = _RANGES.get(dotted, _DEFAULT_RANGE)
                if not lo <= val <= hi:
                    raise bad(dotted)

    walk(cfg, defaults, "")
    if cfg["language"] not in LANGUAGES + ("auto",):
        raise bad("language")
    if cfg["stage"]["mode"] not in STAGE_MODES:
        raise bad("stage.mode")
    if cfg["stage"]["layer"] not in STAGE_LAYERS:
        raise bad("stage.layer")
    if len(cfg["stage"]["monitor"]) > 64 or len(cfg["stage"]["sprites_dir"]) > 4096:
        raise bad("stage.monitor")
    for key in ("start", "end", "dusk"):
        if not _HHMM.match(cfg["sleep"][key]):
            raise bad(f"sleep.{key}")
    for key in ("quiet_start", "quiet_end"):
        if not _HHMM.match(cfg["notify"][key]):
            raise bad(f"notify.{key}")
    if cfg["pace"] not in PACES:
        raise bad("pace")
    if cfg["app"]["theme"] not in THEMES:
        raise bad("app.theme")
    if cfg["app"]["accent"] not in ACCENTS:
        raise bad("app.accent")
    if cfg["sleep"]["start"] == cfg["sleep"]["end"]:
        raise bad("sleep.end")
    if cfg["time"]["egg_wobble_minutes"] > cfg["time"]["egg_minutes"]:
        raise bad("time.egg_wobble_minutes")
    if cfg["poop"]["min_hours_after_meal"] > cfg["poop"]["max_hours_after_meal"]:
        raise bad("poop.min_hours_after_meal")
    if cfg["care"]["great_max"] > cfg["care"]["good_max"]:
        raise bad("care.great_max")
    if cfg["needs"]["critical"] > cfg["needs"]["low"]:
        raise bad("needs.critical")
    for level, weights in cfg["evolution"].items():
        if sum(weights.values()) <= 0:
            raise bad(f"evolution.{level}")


def hhmm_minutes(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


# --- scrittura (pagina Impostazioni dell'app) ------------------------------------------

USER_HEADER = ("# Moriko settings: only the values that differ from the defaults.\n"
               "# All values: `moriko config show`.\n")
_HEADER_RE = re.compile(r"^\s*\[([A-Za-z0-9_.\-]+)\]\s*(#.*)?$")


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("not finite")
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)          # le stringhe JSON sono stringhe TOML valide
    raise ValueError(f"unsupported type {type(value).__name__}")


def _set_line(lines: list[str], dotted: str, value) -> None:
    section, _, key = dotted.rpartition(".")
    rendered = f"{key} = {_toml_value(value)}"
    # intervallo della sezione: [inizio, fine)
    if section:
        start = next((i + 1 for i, ln in enumerate(lines)
                      if (m := _HEADER_RE.match(ln)) and m.group(1) == section), None)
        if start is None:                         # sezione nuova in fondo
            if lines and lines[-1].strip():
                lines.append("")
            lines += [f"[{section}]", rendered]
            return
    else:
        start = 0
    end = next((i for i in range(start, len(lines)) if _HEADER_RE.match(lines[i])), len(lines))
    key_re = re.compile(rf"^(\s*){re.escape(key)}\s*=\s*(\"(?:[^\"\\]|\\.)*\"|[^#]*?)(\s*#.*)?$")
    for i in range(start, end):
        m = key_re.match(lines[i])
        if m:
            comment = m.group(3) or ""
            lines[i] = f"{m.group(1)}{rendered}{comment}"
            return
    insert = end
    while insert > start and not lines[insert - 1].strip():
        insert -= 1
    if not section and insert == 0:
        insert = sum(1 for ln in lines[:end] if ln.lstrip().startswith("#") or not ln.strip())
        insert = min(insert, end)
    lines.insert(insert, rendered)


def set_values(values: dict, path: Path | None = None) -> dict:
    """Scrive i valori (chiave puntata -> valore) nel file utente, conservando commenti e
    ordine; prima controlla che il risultato sia valido. Restituisce la nuova configurazione."""
    path = config_path() if path is None else path
    defaults = load_defaults()
    for dotted in values:
        node = defaults
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                raise MorikoError("config_unknown_key", path=str(path), key=dotted)
            node = node[part]
        if isinstance(node, dict):
            raise MorikoError("config_bad_value", path=str(path), key=dotted)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise MorikoError("unsafe_path", path=str(path))
    text = _read_user_text(path) if path.exists() else USER_HEADER
    lines = text.splitlines()
    try:
        for dotted, value in values.items():
            _set_line(lines, dotted, value)
    except ValueError:
        raise MorikoError("config_bad_value", path=str(path), key=next(iter(values))) from None
    new_text = "\n".join(lines).rstrip("\n") + "\n"
    try:
        user = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        raise MorikoError("config_invalid", path=str(path), detail=str(exc)) from None
    cfg = load_defaults()
    _merge(cfg, user, path, "")
    validate(cfg, path)                  # niente scrittura se il risultato non è valido
    _atomic_write(path, new_text)
    return cfg


def _read_user_text(path: Path) -> str:
    if path.stat().st_size > MAX_CONFIG_BYTES:
        raise MorikoError("config_invalid", path=str(path), detail="file too large")
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MorikoError("config_invalid", path=str(path), detail=str(exc)) from None


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise MorikoError("config_invalid", path=str(path), detail=exc.strerror or str(exc)) from None
