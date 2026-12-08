"""Linee evolutive, lette dalla sezione "lines" di sprites.json.

Nessun nome di forma è scritto nel codice: per aggiungere una linea basta aggiungerla a
sprites.json (con i suoi sprite). Il file non è considerato affidabile: struttura e nomi
sono controllati, e ogni forma può comparire una sola volta in tutte le linee.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

GRADES = ("great", "normal", "neglected")   # adulto: cura ottima, normale, trascurato
MAX_JSON_BYTES = 1024 * 1024
MAX_LINES = 32
_NAME = re.compile(r"^[a-z0-9_]{1,32}$")


class LinesError(ValueError):
    pass


@dataclass(frozen=True)
class Line:
    name: str
    egg: str
    baby: str
    teen: str
    adult: dict[str, str]          # grado -> forma

    @property
    def forms(self) -> tuple[str, ...]:
        return (self.egg, self.baby, self.teen) + tuple(self.adult[g] for g in GRADES)

    def form_for(self, phase: str, grade: str = "normal") -> str:
        return {"egg": self.egg, "baby": self.baby, "teen": self.teen}.get(phase) \
            or self.adult[grade]


def sprites_dir() -> Path:
    """Cartella degli sprite inclusa: assets/ in sviluppo, share/moriko una volta installato."""
    here = Path(__file__).resolve().parent.parent
    candidates = [here / "assets" / "sprites",
                  Path(sys.prefix) / "share" / "moriko" / "sprites"]
    for c in candidates:
        if (c / "sprites.json").is_file():
            return c
    return candidates[0]


def _name(val: object, what: str) -> str:
    if not isinstance(val, str) or not _NAME.match(val):
        raise LinesError(what)
    return val


def parse(raw: object) -> tuple[dict[str, Line], dict[str, frozenset[str]]]:
    """Dal contenuto di sprites.json: le linee (nell'ordine del file) e, per ogni forma,
    i nomi delle sue animazioni."""
    if not isinstance(raw, dict):
        raise LinesError("root")
    lines_raw = raw.get("lines")
    if not isinstance(lines_raw, dict) or not 1 <= len(lines_raw) <= MAX_LINES:
        raise LinesError("lines")
    lines: dict[str, Line] = {}
    seen: set[str] = set()
    for name, spec in lines_raw.items():
        name = _name(name, "lines: name")
        if not isinstance(spec, dict) or set(spec) != {"egg", "baby", "teen", "adult"}:
            raise LinesError(f"lines.{name}")
        adult = spec["adult"]
        if not isinstance(adult, dict) or set(adult) != set(GRADES):
            raise LinesError(f"lines.{name}.adult")
        line = Line(name,
                    _name(spec["egg"], f"lines.{name}.egg"),
                    _name(spec["baby"], f"lines.{name}.baby"),
                    _name(spec["teen"], f"lines.{name}.teen"),
                    {g: _name(adult[g], f"lines.{name}.adult.{g}") for g in GRADES})
        for form in line.forms:
            if form in seen:
                raise LinesError(f"lines.{name}: {form} twice")
            seen.add(form)
        lines[name] = line
    chars = raw.get("characters")
    if not isinstance(chars, dict):
        raise LinesError("characters")
    anims: dict[str, frozenset[str]] = {}
    for form in seen:
        c = chars.get(form)
        a = c.get("animations") if isinstance(c, dict) else None
        if not isinstance(a, dict):
            raise LinesError(f"characters.{form}")
        anims[form] = frozenset(k for k in a if isinstance(k, str))
    return lines, anims


def load(root: Path | None = None) -> tuple[dict[str, Line], dict[str, frozenset[str]]]:
    path = Path(root or sprites_dir()) / "sprites.json"
    try:
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise LinesError(f"{path}: not a regular file")
        if info.st_size > MAX_JSON_BYTES:
            raise LinesError(f"{path}: too large")
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        if isinstance(exc, LinesError):
            raise
        raise LinesError(f"{path}: {exc}") from None
    return parse(raw)


LINES, _ANIMS = load()
DEFAULT_LINE = next(iter(LINES))
FORMS = tuple(f for line in LINES.values() for f in line.forms)
EGG_FORMS = tuple(line.egg for line in LINES.values())
ADULT_FORMS = tuple(line.adult[g] for line in LINES.values() for g in GRADES)
_LINE_OF = {f: line.name for line in LINES.values() for f in line.forms}
_GRADE_OF = {line.adult[g]: g for line in LINES.values() for g in GRADES}


def line_of(form: str) -> str | None:
    return _LINE_OF.get(form)


def grade_of(form: str) -> str | None:
    """'great', 'normal' o 'neglected' per gli adulti; None per uova, cuccioli e giovani."""
    return _GRADE_OF.get(form)


def has_anim(form: str, anim: str) -> bool:
    return anim in _ANIMS.get(form, ())


def lineage(form: str) -> tuple[str, ...]:
    """Le forme già attraversate per arrivare a questa (uovo escluso), lei compresa."""
    line = LINES.get(_LINE_OF.get(form, ""))
    if line is None or form == line.egg:
        return ()
    if form == line.baby:
        return (line.baby,)
    if form == line.teen:
        return (line.baby, line.teen)
    return (line.baby, line.teen, form)
