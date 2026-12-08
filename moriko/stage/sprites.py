"""Catalogo degli sprite letto da sprites.json, validato. Nessuna dipendenza da GTK.

Tutto ciò che il palco disegna arriva da qui: per cambiare gli sprite basta sostituire la
cartella (stesso formato), senza toccare il codice.
"""

from __future__ import annotations

import json
import math
import os
import re
import stat
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from ..lines import EGG_FORMS, LINES
from ..seasons import SEASONS
from ..state import FORMS

MAX_JSON_BYTES = 1024 * 1024
MAX_PNG_BYTES = 4 * 1024 * 1024
_NAME = re.compile(r"^[a-z0-9_]{1,32}$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# Il minimo indispensabile perché il palco funzioni; il resto è facoltativo.
REQUIRED_CHARACTER_ANIMS = {egg: ("idle", "wobble", "hatch") for egg in EGG_FORMS}
REQUIRED_ANIMS = ("idle",)
REQUIRED_OBJECTS = ("poop", "zzz", "heart")


class SpriteError(ValueError):
    pass


@dataclass(frozen=True)
class Anim:
    path: Path
    frames: int
    fps: float
    loop: bool
    width: int    # larghezza di un fotogramma
    height: int

    @property
    def duration(self) -> float:
        return self.frames / self.fps

    def frame_at(self, elapsed: float) -> int:
        """Fotogramma da mostrare `elapsed` secondi dopo l'inizio dell'animazione."""
        n = int(max(0.0, elapsed) * self.fps)
        return n % self.frames if self.loop else min(n, self.frames - 1)


@dataclass(frozen=True)
class SpriteSet:
    root: Path
    frame_size: tuple[int, int]
    anchor: tuple[int, int]
    characters: dict[str, dict[str, Anim]]
    objects: dict[str, Anim]
    icons: dict[str, Path]
    # paesaggi dell'app: linea -> stagione -> momento (day, dusk, night) -> file; facoltativi
    backgrounds: dict[str, dict[str, dict[str, Path]]] = None  # type: ignore[assignment]
    bg_size: tuple[int, int] = (75, 100)
    ground_y: int = 88

    def background(self, line: str, season: str, moment: str) -> Path | None:
        """Il paesaggio della linea (o il primo, se la linea non ne ha uno)."""
        if not self.backgrounds:
            return None
        land = self.backgrounds.get(line) or next(iter(self.backgrounds.values()))
        return land[season][moment]

    def anim(self, form: str, name: str) -> Anim:
        """L'animazione richiesta; se la forma non ce l'ha, quella di riposo."""
        anims = self.characters[form]
        return anims.get(name) or anims["idle"]

    def has(self, form: str, name: str) -> bool:
        return name in self.characters.get(form, {})


def default_dir() -> Path:
    """Cartella inclusa: assets/ del progetto in sviluppo, share/moriko una volta installato."""
    here = Path(__file__).resolve().parent.parent.parent
    candidates = [here / "assets" / "sprites",
                  Path(sys.prefix) / "share" / "moriko" / "sprites"]
    for c in candidates:
        if (c / "sprites.json").is_file():
            return c
    return candidates[0]


def png_size(path: Path) -> tuple[int, int]:
    """Larghezza e altezza lette dall'intestazione PNG (senza decodificare l'immagine)."""
    with open(path, "rb") as fh:
        head = fh.read(24)
    if len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        raise SpriteError(f"{path.name}: not a PNG")
    return struct.unpack(">II", head[16:24])


def _int(obj: object, lo: int, hi: int, what: str) -> int:
    if isinstance(obj, bool) or not isinstance(obj, int) or not lo <= obj <= hi:
        raise SpriteError(what)
    return obj


def _pair(obj: object, lo: int, hi: int, what: str) -> tuple[int, int]:
    if not isinstance(obj, list) or len(obj) != 2:
        raise SpriteError(what)
    return (_int(obj[0], lo, hi, what), _int(obj[1], lo, hi, what))


def _safe_file(root: Path, rel: object, what: str) -> Path:
    """Un file dentro la cartella degli sprite: niente percorsi assoluti, '..' o collegamenti."""
    if not isinstance(rel, str) or not rel or len(rel) > 256 or "\x00" in rel:
        raise SpriteError(what)
    parts = Path(rel).parts
    if Path(rel).is_absolute() or ".." in parts:
        raise SpriteError(f"{what}: path outside sprites folder")
    path = root.joinpath(*parts)
    cur = root
    for part in parts:  # nessun componente può essere un collegamento simbolico
        cur = cur / part
        try:
            info = os.lstat(cur)
        except FileNotFoundError:
            raise SpriteError(f"{what}: missing {rel}") from None
        if stat.S_ISLNK(info.st_mode):
            raise SpriteError(f"{what}: symbolic link {rel}")
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PNG_BYTES:
        raise SpriteError(f"{what}: not a regular file or too large")
    return path


def _anim(root: Path, raw: object, frame_size: tuple[int, int], what: str) -> Anim:
    if not isinstance(raw, dict):
        raise SpriteError(what)
    fw, fh = (_pair(raw["frame_size"], 1, 256, what) if "frame_size" in raw else frame_size)
    frames = _int(raw.get("frames"), 1, 64, f"{what}.frames")
    fps = raw.get("fps")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) \
            or not 0.1 <= fps <= 60:
        raise SpriteError(f"{what}.fps")
    loop = raw.get("loop")
    if not isinstance(loop, bool):
        raise SpriteError(f"{what}.loop")
    path = _safe_file(root, raw.get("file"), what)
    w, h = png_size(path)
    if (w, h) != (fw * frames, fh):
        raise SpriteError(f"{what}: image is {w}x{h}, expected {fw * frames}x{fh}")
    return Anim(path=path, frames=frames, fps=float(fps), loop=loop, width=fw, height=fh)


def load(root: Path | None = None) -> SpriteSet:
    root = Path(root) if root else default_dir()
    meta = root / "sprites.json"
    try:
        info = os.lstat(meta)
    except FileNotFoundError:
        raise SpriteError(f"missing {meta}") from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise SpriteError("sprites.json: not a regular file")
    if info.st_size > MAX_JSON_BYTES:
        raise SpriteError("sprites.json: too large")
    try:
        raw = json.loads(meta.read_text(encoding="utf-8"),
                         parse_constant=lambda c: (_ for _ in ()).throw(SpriteError(c)))
    except (ValueError, RecursionError, UnicodeDecodeError) as exc:
        raise SpriteError(f"sprites.json: {exc}") from None
    if not isinstance(raw, dict) or raw.get("version") != 1:
        raise SpriteError("sprites.json: version")
    if raw.get("facing", "right") != "right":
        raise SpriteError("facing")
    frame_size = _pair(raw.get("frame_size"), 1, 256, "frame_size")
    anchor = _pair(raw.get("anchor"), 0, 256, "anchor")
    if anchor[0] > frame_size[0] or anchor[1] > frame_size[1]:
        raise SpriteError("anchor")

    chars_raw = raw.get("characters")
    if not isinstance(chars_raw, dict):
        raise SpriteError("characters")
    characters: dict[str, dict[str, Anim]] = {}
    for form in FORMS:
        anims_raw = (chars_raw.get(form) or {}).get("animations") \
            if isinstance(chars_raw.get(form), dict) else None
        if not isinstance(anims_raw, dict):
            raise SpriteError(f"characters.{form}")
        anims = {}
        for name, a in anims_raw.items():
            if not isinstance(name, str) or not _NAME.match(name):
                raise SpriteError(f"characters.{form}: animation name")
            anims[name] = _anim(root, a, frame_size, f"characters.{form}.{name}")
        for need in REQUIRED_CHARACTER_ANIMS.get(form, REQUIRED_ANIMS):
            if need not in anims:
                raise SpriteError(f"characters.{form}: missing {need}")
        characters[form] = anims

    objs_raw = raw.get("objects")
    if not isinstance(objs_raw, dict):
        raise SpriteError("objects")
    objects = {}
    for name, o in objs_raw.items():
        if not isinstance(name, str) or not _NAME.match(name):
            raise SpriteError("objects: name")
        objects[name] = _anim(root, o, frame_size, f"objects.{name}")
    for need in REQUIRED_OBJECTS:
        if need not in objects:
            raise SpriteError(f"objects: missing {need}")

    icons = {}
    icons_raw = raw.get("icons", {})
    if not isinstance(icons_raw, dict):
        raise SpriteError("icons")
    for name, i in icons_raw.items():
        if not isinstance(name, str) or not _NAME.match(name) or not isinstance(i, dict):
            raise SpriteError("icons: name")
        icons[name] = _safe_file(root, i.get("file"), f"icons.{name}")

    bg_size, ground_y, backgrounds = _backgrounds(root, raw.get("backgrounds"))
    return SpriteSet(root=root, frame_size=frame_size, anchor=anchor, characters=characters,
                     objects=objects, icons=icons, backgrounds=backgrounds, bg_size=bg_size,
                     ground_y=ground_y)


MOMENTS = ("day", "dusk", "night")


def _backgrounds(root: Path, raw: object):
    """Sezione facoltativa "backgrounds": un paesaggio per linea, 4 stagioni x 3 momenti."""
    if raw is None:
        return (75, 100), 88, {}
    if not isinstance(raw, dict):
        raise SpriteError("backgrounds")
    size = _pair(raw.get("size"), 1, 512, "backgrounds.size")
    ground = raw.get("ground_y")
    if isinstance(ground, bool) or not isinstance(ground, int) or not 0 < ground < size[1]:
        raise SpriteError("backgrounds.ground_y")
    lands = raw.get("landscapes")
    if not isinstance(lands, dict) or not 1 <= len(lands) <= 32:
        raise SpriteError("backgrounds.landscapes")
    out: dict[str, dict[str, dict[str, Path]]] = {}
    for name, land in lands.items():
        what = f"backgrounds.landscapes.{name}"
        if not isinstance(name, str) or not _NAME.match(name) or not isinstance(land, dict):
            raise SpriteError(what)
        line = land.get("line")
        if line not in LINES or line in out:
            raise SpriteError(f"{what}.line")
        seasons = land.get("seasons")
        if not isinstance(seasons, dict) or set(seasons) != set(SEASONS):
            raise SpriteError(f"{what}.seasons")
        out[line] = {}
        for season in SEASONS:
            moments = seasons[season]
            if not isinstance(moments, dict) or set(moments) != set(MOMENTS):
                raise SpriteError(f"{what}.{season}")
            out[line][season] = {}
            for m in MOMENTS:
                path = _safe_file(root, moments[m], f"{what}.{season}.{m}")
                if png_size(path) != size:
                    raise SpriteError(f"{what}.{season}.{m}: size")
                out[line][season][m] = path
    return size, ground, out
