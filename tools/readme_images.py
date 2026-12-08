#!/usr/bin/env python3
"""Genera le immagini dei README (docs/images) dagli sprite di Moriko.

- forms/<forma>.png: il personaggio animato (APNG, lo mostrano GitHub e i browser)
- activities/<attività>.png: Mokko mentre mangia, fa la doccia, gioca, dorme…
- banner.png: la radura con tutti gli spiritelli

Uso: python3 tools/readme_images.py   (dalla cartella del progetto)
Solo ingrandimenti interi "nearest": la pixel art resta nitida. Nessun disegno nuovo.
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_foreign("cairo")
import cairo  # noqa: E402
from gi.repository import GdkPixbuf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "assets" / "sprites"
OUT = ROOT / "docs" / "images"
META = json.loads((SPRITES / "sprites.json").read_text())
SCALE = 4


# --- APNG ------------------------------------------------------------------------

def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _raw(pb: GdkPixbuf.Pixbuf) -> bytes:
    w, h, rs = pb.get_width(), pb.get_height(), pb.get_rowstride()
    px = pb.get_pixels()
    return b"".join(b"\x00" + px[y * rs: y * rs + w * 4] for y in range(h))


def write_apng(path: Path, frames: list[GdkPixbuf.Pixbuf], fps: float) -> None:
    w, h = frames[0].get_width(), frames[0].get_height()
    out = [b"\x89PNG\r\n\x1a\n", _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))]
    if len(frames) > 1:
        out.append(_chunk(b"acTL", struct.pack(">II", len(frames), 0)))
    seq = 0
    delay = (1000, max(1, round(fps * 1000)))
    for i, f in enumerate(frames):
        data = zlib.compress(_raw(f), 9)
        if len(frames) > 1:
            out.append(_chunk(b"fcTL", struct.pack(">IIIIIHHBB", seq, w, h, 0, 0, *delay, 1, 0)))
            seq += 1
        if i == 0:
            out.append(_chunk(b"IDAT", data))
        else:
            out.append(_chunk(b"fdAT", struct.pack(">I", seq) + data))
            seq += 1
    out.append(_chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(out))


# --- sprite ----------------------------------------------------------------------

def anim(form: str, name: str):
    a = META["characters"][form]["animations"][name]
    return GdkPixbuf.Pixbuf.new_from_file(str(SPRITES / a["file"])), a["frames"], a["fps"]


def obj(name: str):
    o = META["objects"][name]
    return (GdkPixbuf.Pixbuf.new_from_file(str(SPRITES / o["file"])), o["frames"],
            o["frame_size"][0], o["frame_size"][1])


def frame(pb, i: int, w: int = 32, h: int = 32) -> GdkPixbuf.Pixbuf:
    return pb.new_subpixbuf(i * w, 0, w, h)


def head_row(pb) -> int:
    """La prima riga con pixel visibili (la cima della testa)."""
    px, rs = pb.get_pixels(), pb.get_rowstride()
    for y in range(pb.get_height()):
        if any(px[y * rs + x * 4 + 3] for x in range(pb.get_width())):
            return y
    return 0


def canvas(w: int, h: int) -> GdkPixbuf.Pixbuf:
    c = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, w, h)
    c.fill(0)
    return c


def paste(dst, src, x: int, y: int) -> None:
    w, h = src.get_width(), src.get_height()
    src.composite(dst, x, y, w, h, x, y, 1, 1, GdkPixbuf.InterpType.NEAREST, 255)


def big(pb, k: int = SCALE):
    return pb.scale_simple(pb.get_width() * k, pb.get_height() * k, GdkPixbuf.InterpType.NEAREST)


# --- immagini --------------------------------------------------------------------

def forms() -> None:
    """Una figurina animata per ogni forma di ogni linea (sezione "lines" di sprites.json)."""
    for line in META["lines"].values():
        todo = [(line["egg"], "wobble"), (line["baby"], "happy"), (line["teen"], "happy"),
                (line["adult"]["great"], "glow"), (line["adult"]["normal"], "happy"),
                (line["adult"]["neglected"], "idle")]
        for form, name in todo:
            if name not in META["characters"][form]["animations"]:
                name = "happy"                 # chi non brilla, sorride
            make_form(form, name)


def make_form(form: str, name: str) -> None:
    pb, n, fps = anim(form, name)
    write_apng(OUT / "forms" / f"{form}.png", [big(frame(pb, i)) for i in range(n)], fps)


# (attività, animazione, oggetto, posizione dell'oggetto)
ACTIVITIES = (
    ("feed", "eat", "food_berry", "mouth"),
    ("clean", "bathe", "shower", "above"),
    ("play", "happy", "ball", "side"),
    ("sleep", "sleep", "zzz", "head"),
    ("pet", "happy", "heart", "head"),
    ("medicine", "sick", "medicine", "mouth"),
    ("poop", "idle", "poop", "side"),
    ("garden", "happy", "plant_4", "side"),
    ("story", "happy", "book", "mouth"),
    ("butterfly", "look", "butterfly", "above"),
    ("treasures", "happy", "treasure_crystal", "head"),
)


def activities() -> None:
    W, H = 52, 48                              # tela in pixel dello sprite
    cx, ground = 18, 44                        # personaggio a sinistra, piedi a terra
    for act, name, oname, where in ACTIVITIES:
        pb, n, fps = anim("mokko", name)
        opb, on, ow, oh = obj(oname)
        frames = []
        steps = max(n, on) if on > 1 else n
        for i in range(steps):
            c = canvas(W, H)
            paste(c, frame(pb, i % n), cx - 16, ground - 30)
            o = frame(opb, i % on, ow, oh)
            if where == "mouth":
                ox, oy = cx + 11 - ow // 2, ground - oh
            elif where == "side":
                ox, oy = cx + 20 - ow // 2, ground - oh
            elif where == "head":                 # appoggiato sulla testa, come sul palco
                ox, oy = cx + (2 if oname == "zzz" else -ow // 2), \
                    ground - 30 + head_row(frame(pb, i % n)) - oh + 2
            else:                               # above: il soffione sopra la testa
                ox, oy = cx + 6 - ow // 2, max(0, ground - 30 - oh + 4)
            paste(c, o, max(0, min(W - ow, ox)), max(0, oy))
            frames.append(big(c))
        write_apng(OUT / "activities" / f"{act}.png", frames, fps)


def banner() -> None:
    w, h, k = 1280, 360, 5
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(s)
    sky = cairo.LinearGradient(0, 0, 0, h)
    sky.add_color_stop_rgb(0, 0.84, 0.95, 1.0)
    sky.add_color_stop_rgb(0.75, 0.94, 0.98, 0.90)
    cr.set_source(sky)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    def tree(x, y, r, far=False):
        g = cairo.RadialGradient(x - r * 0.3, y - r * 0.4, r * 0.1, x, y, r)
        c1, c2 = ((0.76, 0.91, 0.70), (0.58, 0.81, 0.58)) if far else \
                 ((0.66, 0.87, 0.60), (0.44, 0.72, 0.47))
        g.add_color_stop_rgb(0, *c1)
        g.add_color_stop_rgb(1, *c2)
        if not far:
            cr.set_source_rgb(0.76, 0.60, 0.47)
            cr.rectangle(x - 7, y + r * 0.6, 14, h)
            cr.fill()
        cr.set_source(g)
        cr.arc(x, y, r, 0, 2 * math.pi)
        cr.fill()

    grass_y = h - 70
    for x, y, r in ((60, 200, 90), (1210, 190, 100), (230, 230, 60), (1050, 235, 60)):
        tree(x, y, r, far=True)
    for x, y, r in ((120, 215, 70), (1150, 225, 75)):
        tree(x, y, r)
    grass = cairo.LinearGradient(0, grass_y, 0, h)
    grass.add_color_stop_rgb(0, 0.73, 0.93, 0.69)
    grass.add_color_stop_rgb(1, 0.56, 0.83, 0.60)
    cr.set_source(grass)
    cr.rectangle(0, grass_y, w, h)
    cr.fill()
    for i, (x, col) in enumerate(((180, (1, .68, .78)), (330, (1, 1, 1)), (520, (.81, .73, 1)),
                                  (760, (1, .68, .78)), (930, (1, 1, 1)), (1090, (.81, .73, 1)))):
        cr.set_source_rgb(*col)
        cr.arc(x, grass_y + 24 + (i % 3) * 12, 5, 0, 2 * math.pi)
        cr.fill()
    # funghetto
    cr.set_source_rgb(1.0, 0.95, 0.86)
    cr.rectangle(1196, grass_y - 22, 12, 24)
    cr.fill()
    cr.set_source_rgb(1.0, 0.55, 0.55)
    cr.arc(1202, grass_y - 20, 20, math.pi, 0)
    cr.fill()

    def sprite(path: Path, fr: int, x: float, y: float, fw=32, fh=32, kk=k):
        img = cairo.ImageSurface.create_from_png(str(path))
        cr.save()
        cr.translate(x, y)
        cr.scale(kk, kk)
        cr.set_source_surface(img, -fr * fw, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.rectangle(0, 0, fw, fh)
        cr.fill()
        cr.restore()

    feet = grass_y + 14 - 30 * k              # piedi (y=30 del fotogramma) sul prato
    line = (("ghiandino", "idle", 0), ("mokko", "happy", 1), ("mokkun", "idle", 0),
            ("hotaruppi", "glow", 0), ("kinopon", "happy", 2), ("karepachi", "idle", 0))
    gap = 168
    x0 = (w - gap * (len(line) - 1) - 32 * k) // 2
    for i, (form, a, fr) in enumerate(line):
        f = META["characters"][form]["animations"][a]["file"]
        sprite(SPRITES / f, fr, x0 + i * gap, feet)
    heart = SPRITES / META["objects"]["heart"]["file"]
    sprite(heart, 0, x0 + gap * 1 + 100, feet - 10, 12, 12, 3)
    sprite(heart, 0, x0 + gap * 4 + 110, feet - 4, 12, 12, 3)
    cr.select_font_face("Nunito", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(76)
    title = "Moriko"
    ext = cr.text_extents(title)
    tx, ty = (w - ext.width) / 2 - ext.x_bearing, 92
    cr.set_source_rgba(1, 1, 1, 0.9)
    for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (-2, -2), (2, 2), (-2, 2), (2, -2)):
        cr.move_to(tx + dx, ty + dy)
        cr.show_text(title)
    cr.set_source_rgb(0.29, 0.23, 0.32)
    cr.move_to(tx, ty)
    cr.show_text(title)
    OUT.mkdir(parents=True, exist_ok=True)
    s.write_to_png(str(OUT / "banner.png"))


if __name__ == "__main__":
    forms()
    activities()
    banner()
    print("ok:", OUT)
