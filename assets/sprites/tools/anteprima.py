import json, sys
from PIL import Image, ImageDraw
out = sys.argv[1]; Z = int(sys.argv[2]) if len(sys.argv) > 2 else 4
meta = json.load(open(f"{out}/sprites.json"))
names = sys.argv[3].split(",") if len(sys.argv) > 3 else list(meta["characters"])
rows = []
for n in names:
    for an, a in meta["characters"][n]["animations"].items():
        rows.append((f"{n}/{an}", Image.open(f"{out}/{a['file']}")))
W = 170 + max(r[1].width for r in rows) * Z + 20
H = sum(r[1].height * Z + 8 for r in rows) + 10
bg = Image.new("RGB", (W, H), (58, 62, 74)); d = ImageDraw.Draw(bg)
y = 5
for label, im in rows:
    # fondo a scacchi chiaro/scuro alternato per controllare il contorno
    big = im.resize((im.width * Z, im.height * Z), Image.NEAREST)
    for i in range(im.width // 32):
        col = (196, 182, 226) if i % 2 else (40, 44, 52)
        d.rectangle([170 + i * 32 * Z, y, 170 + (i + 1) * 32 * Z - 1, y + 32 * Z - 1], fill=col)
    bg.paste(big, (170, y), big)
    d.text((8, y + 14), label, fill=(240, 240, 240))
    y += im.height * Z + 8
bg.save(sys.argv[4] if len(sys.argv) > 4 else "/tmp/prev.png")
