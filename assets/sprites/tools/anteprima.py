"""Anteprima degli sprite di Moriko.

  python3 tools/anteprima.py <cartella> [zoom] [personaggi,separati,da,virgole] [uscita.png]
  python3 tools/anteprima.py <cartella> --oggetti uscita.png     (oggetti e icone)
  python3 tools/anteprima.py <cartella> --paesaggi uscita.png    (i 36 paesaggi)
"""
import json, sys
from PIL import Image, ImageDraw

def personaggi(out, Z, names, dest, meta):
    rows = []
    for n in names:
        for an, a in meta["characters"][n]["animations"].items():
            rows.append((f"{n}/{an}", Image.open(f"{out}/{a['file']}")))
    W = 170 + max(r[1].width for r in rows) * Z + 20
    H = sum(r[1].height * Z + 8 for r in rows) + 10
    bg = Image.new("RGB", (W, H), (58, 62, 74)); d = ImageDraw.Draw(bg); y = 5
    for label, im in rows:
        big = im.resize((im.width * Z, im.height * Z), Image.NEAREST)
        for i in range(im.width // 32):   # fondo alternato chiaro/scuro per controllare il contorno
            d.rectangle([170 + i * 32 * Z, y, 170 + (i + 1) * 32 * Z - 1, y + 32 * Z - 1], fill=(196, 182, 226) if i % 2 else (40, 44, 52))
        bg.paste(big, (170, y), big); d.text((8, y + 14), label, fill=(240, 240, 240)); y += im.height * Z + 8
    bg.save(dest)

def oggetti(out, dest, meta, Z=5):
    items = []
    for n, o in meta["objects"].items():
        im = Image.open(f"{out}/{o['file']}"); w, h = o["frame_size"]
        for i in range(o["frames"]): items.append((f"{n}:{i}", im.crop((i * w, 0, i * w + w, h))))
    for n, o in meta["icons"].items(): items.append((f"icona {n}", Image.open(f"{out}/{o['file']}")))
    cols, cw = 8, 24 * Z + 14
    W = Image.new("RGB", (cols * cw, ((len(items) + cols - 1) // cols) * (cw + 14)), (196, 182, 226)); d = ImageDraw.Draw(W)
    for k, (n, im) in enumerate(items):
        x, y = (k % cols) * cw, (k // cols) * (cw + 14)
        b = im.resize((im.width * Z, im.height * Z), Image.NEAREST); W.paste(b, (x + 6, y + 6), b); d.text((x + 6, y + cw), n, fill=(20, 20, 30))
    W.save(dest)

def paesaggi(out, dest, meta, Z=2):
    bgs = meta["backgrounds"]; w, h = bgs["size"]; lands = list(bgs["landscapes"])
    cols = [(s, t) for s in ("spring", "summer", "autumn", "winter") for t in ("day", "dusk", "night")]
    W = Image.new("RGB", (110 + len(cols) * (w * Z + 4), 20 + len(lands) * (h * Z + 4)), (30, 30, 34)); d = ImageDraw.Draw(W)
    for j, (s, t) in enumerate(cols): d.text((110 + j * (w * Z + 4), 4), f"{s} {t}", fill=(220, 220, 220))
    for r, l in enumerate(lands):
        d.text((6, 20 + r * (h * Z + 4) + h * Z // 2), l, fill=(240, 240, 240))
        for j, (s, t) in enumerate(cols):
            im = Image.open(f"{out}/{bgs['landscapes'][l]['seasons'][s][t]}").resize((w * Z, h * Z), Image.NEAREST)
            W.paste(im, (110 + j * (w * Z + 4), 20 + r * (h * Z + 4)))
    W.save(dest)

if __name__ == "__main__":
    out = sys.argv[1]; meta = json.load(open(f"{out}/sprites.json"))
    if len(sys.argv) > 2 and sys.argv[2] == "--oggetti": oggetti(out, sys.argv[3], meta)
    elif len(sys.argv) > 2 and sys.argv[2] == "--paesaggi": paesaggi(out, sys.argv[3], meta)
    else:
        Z = int(sys.argv[2]) if len(sys.argv) > 2 else 4
        names = sys.argv[3].split(",") if len(sys.argv) > 3 else list(meta["characters"])
        personaggi(out, Z, names, sys.argv[4] if len(sys.argv) > 4 else "anteprima.png", meta)
