"""Generatore degli sprite di Moriko (pixel art 32x32, stile A: contorno scuro)."""
import json, math, os, random
from PIL import Image

S = 32
GROUND = 29          # ultima riga occupata dai piedi (ancora: x=16, y=30)
OUT = (34, 40, 30)

def rgba(c, a=255): return tuple(c[:3]) + (a,)

def mix(a, b, t): return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))

class Canvas:
    def __init__(self, w=S, h=S):
        self.im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); self.p = self.im.load(); self.w, self.h = w, h
    def put(self, x, y, c, a=255):
        x, y = int(round(x)), int(round(y))
        if 0 <= x < self.w and 0 <= y < self.h:
            if a >= 255 or self.p[x, y][3] == 0:
                self.p[x, y] = rgba(c, a)
            else:
                old = self.p[x, y]; t = a / 255
                self.p[x, y] = rgba(mix(old, c, t), max(old[3], a))
    def get(self, x, y):
        return self.p[x, y] if 0 <= x < self.w and 0 <= y < self.h else (0, 0, 0, 0)

def outline(cv, color=OUT, mask=None):
    """contorno di 1 px attorno ai pixel opachi (4-vicini)."""
    pts = []
    for y in range(cv.h):
        for x in range(cv.w):
            if cv.p[x, y][3] == 0:
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    q = cv.get(x+dx, y+dy)
                    if q[3] >= 200 and q[:3] != color:
                        pts.append((x, y)); break
    for x, y in pts: cv.put(x, y, color)

# ---------------------------------------------------------------- corpi
def body(cv, shape, pal, cx, base, rx, ry, sq=1.0, tint=None, speckle=True, seed=1):
    """disegna un corpo pieno con ombreggiatura. sq<1 schiaccia, >1 allunga (base fissa)."""
    rx2, ry2 = rx / math.sqrt(sq), ry * sq
    cy = base - ry2
    rnd = random.Random(seed)
    spots = {(rnd.randrange(32), rnd.randrange(32)) for _ in range(40)}
    for y in range(S):
        for x in range(S):
            dx, dy = (x + .5 - cx) / rx2, (y + .5 - cy) / ry2
            ang = math.atan2(dy, dx); d = math.hypot(dx, dy)
            edge = 1.0
            if shape == "moss": edge += 0.07 * math.sin(ang * 7)
            elif shape == "leaf":
                # punta in alto, base arrotondata
                if dy < 0: edge = 1.0 - 0.55 * abs(dx) * (-dy) ** 0.5 * 1.2
            elif shape == "acorn": edge = 1.0
            elif shape == "stem": edge = 1.0
            if d <= edge and y <= base:
                sh = (-0.55 * dx - 0.85 * dy)
                c = pal["hi"] if sh > 0.62 else pal["light"] if sh > 0.18 else pal["mid"] if sh > -0.42 else pal["dark"]
                if speckle and (x, y) in spots and sh < 0.6:
                    c = pal["dark"] if c != pal["dark"] else pal["mid"]
                if tint: c = mix(c, tint[0], tint[1])
                cv.put(x, y, c)
    return cy, rx2, ry2

def eyes(cv, cx, ey, gap, state, col=(28, 26, 24), big=False):
    xs = (cx - gap - 1, cx + gap - 1)
    for ex in xs:
        ex = int(round(ex))
        if state == "open":
            for yy in range(3 if big else 2):
                cv.put(ex, ey + yy - 1, col); cv.put(ex + 1, ey + yy - 1, col)
            cv.put(ex + 1, ey - 1, (255, 255, 255))
        elif state == "blink" or state == "closed":
            cv.put(ex, ey, col); cv.put(ex + 1, ey, col)
        elif state == "happy":          # ^ ^
            cv.put(ex, ey, col); cv.put(ex + 1, ey - 1, col); cv.put(ex + 2, ey, col)
        elif state == "sad":
            for yy in range(2): cv.put(ex, ey + yy, col); cv.put(ex + 1, ey + yy, col)
            cv.put(ex + (0 if ex < cx else 1), ey - 2, col)   # sopracciglio inclinato
        elif state == "swirl":          # malato: x
            cv.put(ex, ey - 1, col); cv.put(ex + 1, ey, col); cv.put(ex, ey + 1, col); cv.put(ex + 2, ey - 1, col); cv.put(ex + 2, ey + 1, col)
        elif state == "angry":
            for yy in range(2): cv.put(ex, ey + yy, col); cv.put(ex + 1, ey + yy, col)
            if ex < cx: cv.put(ex - 1, ey - 2, col); cv.put(ex, ey - 2, col); cv.put(ex + 1, ey - 1, col)
            else: cv.put(ex + 2, ey - 2, col); cv.put(ex + 1, ey - 2, col); cv.put(ex, ey - 1, col)
        elif state == "squint":         # > < (sta per starnutire)
            if ex < cx: cv.put(ex, ey - 1, col); cv.put(ex + 1, ey, col); cv.put(ex, ey + 1, col)
            else: cv.put(ex + 1, ey - 1, col); cv.put(ex, ey, col); cv.put(ex + 1, ey + 1, col)
        elif state == "look_l":
            for yy in range(2): cv.put(ex - 1, ey + yy - 1, col); cv.put(ex, ey + yy - 1, col)
        elif state == "look_r":
            for yy in range(2): cv.put(ex + 1, ey + yy - 1, col); cv.put(ex + 2, ey + yy - 1, col)

def mouth(cv, cx, my, state, col=(28, 26, 24)):
    cx = int(round(cx))
    if state == "smile": cv.put(cx - 1, my, col); cv.put(cx, my + 1, col); cv.put(cx + 1, my, col)
    elif state == "open":
        for x in (cx - 1, cx, cx + 1): cv.put(x, my, col)
        cv.put(cx - 1, my + 1, col); cv.put(cx, my + 1, (190, 70, 70)); cv.put(cx + 1, my + 1, col)
        for x in (cx - 1, cx, cx + 1): cv.put(x, my + 2, col)
    elif state == "chew": cv.put(cx - 1, my + 1, col); cv.put(cx, my + 1, col); cv.put(cx + 1, my + 1, col)
    elif state == "flat": cv.put(cx - 1, my + 1, col); cv.put(cx, my + 1, col)
    elif state == "frown": cv.put(cx - 1, my + 1, col); cv.put(cx, my, col); cv.put(cx + 1, my + 1, col)
    elif state == "wavy": cv.put(cx - 2, my + 1, col); cv.put(cx - 1, my, col); cv.put(cx, my + 1, col); cv.put(cx + 1, my, col)
    elif state == "yawn":
        cv.put(cx - 1, my, col); cv.put(cx, my, col); cv.put(cx + 1, my, col)
        for yy in (my + 1, my + 2):
            cv.put(cx - 2, yy, col); cv.put(cx - 1, yy, (150, 50, 60)); cv.put(cx, yy, (190, 70, 70)); cv.put(cx + 1, yy, (150, 50, 60)); cv.put(cx + 2, yy, col)
        cv.put(cx - 1, my + 3, col); cv.put(cx, my + 3, col); cv.put(cx + 1, my + 3, col)
    elif state == "big":
        for x in range(cx - 2, cx + 3): cv.put(x, my, col)
        for x in range(cx - 1, cx + 2): cv.put(x, my + 1, (190, 70, 70))
        cv.put(cx - 2, my + 1, col); cv.put(cx + 2, my + 1, col)
        for x in range(cx - 1, cx + 2): cv.put(x, my + 2, col)

def blush(cv, cx, by, gap, col=(226, 140, 130)):
    for bx in (cx - gap - 3, cx + gap + 1):
        cv.put(bx, by, col); cv.put(bx + 1, by, col)

def tear(cv, x, y):
    cv.put(x, y, (120, 180, 240)); cv.put(x, y + 1, (90, 150, 230)); cv.put(x, y + 2, (90, 150, 230))

def sweat(cv, x, y):
    cv.put(x, y, (170, 220, 255)); cv.put(x, y + 1, (120, 190, 250)); cv.put(x - 1, y + 1, (120, 190, 250)); cv.put(x, y + 2, (90, 160, 240))

def bubble(cv, x, y, r=1):
    col = (210, 240, 255)
    if r == 1:
        cv.put(x, y, col, 200); cv.put(x + 1, y, col, 160); cv.put(x, y + 1, col, 160); cv.put(x + 1, y + 1, (255, 255, 255), 230)
    else:
        for dx, dy in ((0,-1),(1,-1),(-1,0),(2,0),(-1,1),(2,1),(0,2),(1,2)): cv.put(x + dx, y + dy, col, 210)
        cv.put(x, y, (255, 255, 255), 230)

# ---------------------------------------------------------------- palette
MOSS = dict(dark=(70, 110, 52), mid=(104, 150, 70), light=(150, 190, 96), hi=(196, 224, 140))
TEAL = dict(dark=(46, 92, 84), mid=(66, 128, 110), light=(104, 168, 132), hi=(160, 206, 160))
STEM = dict(dark=(170, 150, 118), mid=(214, 196, 160), light=(236, 222, 190), hi=(250, 242, 220))
CAP  = dict(dark=(140, 40, 40), mid=(186, 64, 56), light=(222, 98, 80), hi=(244, 150, 120))
LEAF = dict(dark=(122, 66, 30), mid=(170, 98, 44), light=(206, 136, 62), hi=(232, 178, 96))
ACORN = dict(dark=(112, 70, 36), mid=(156, 102, 54), light=(196, 140, 78), hi=(226, 180, 116))
ACAP = dict(dark=(66, 48, 30), mid=(96, 70, 44), light=(128, 96, 62), hi=(160, 124, 84))
SICK = ((150, 160, 120), 0.45)
WATER = dict(dark=(52, 100, 160), mid=(80, 142, 202), light=(132, 188, 234), hi=(204, 234, 252))
AQUA = dict(dark=(40, 112, 112), mid=(66, 158, 146), light=(116, 198, 176), hi=(186, 234, 216))
LILY = dict(dark=(54, 110, 50), mid=(80, 150, 70), light=(120, 186, 96), hi=(170, 214, 130))
LOTUS = dict(dark=(186, 84, 126), mid=(224, 128, 168), light=(244, 174, 204), hi=(252, 220, 234))
SPROUT = dict(dark=(120, 160, 90), mid=(160, 196, 120), light=(196, 222, 156), hi=(226, 240, 196))
MUD = dict(dark=(74, 54, 38), mid=(104, 78, 56), light=(134, 104, 76), hi=(164, 134, 100))
STONE = dict(dark=(92, 98, 110), mid=(128, 134, 146), light=(166, 172, 184), hi=(206, 210, 220))
RSTONE = dict(dark=(78, 98, 118), mid=(110, 134, 156), light=(150, 174, 196), hi=(196, 214, 230))
CRYST = dict(dark=(104, 76, 170), mid=(146, 116, 222), light=(188, 168, 246), hi=(236, 226, 255))
RUST = dict(dark=(118, 58, 38), mid=(158, 88, 54), light=(194, 122, 78), hi=(220, 162, 118))

GRUMPY = {"karepachi", "doromochi", "sabikko"}
GLOWERS = {"hotaruppi": (240, 250, 150), "kirarin": (220, 200, 255)}

def feet(cv, cx, base, col, wide=4):
    for fx in (cx - wide, cx + wide - 1):
        cv.put(fx, base, col); cv.put(fx + 1, base, col)

def fill_ellipse(cv, ecx, ecy, rx, ry, pal, cut_below=None, tint=None, alpha=255):
    for y in range(S):
        for x in range(S):
            dxn, dyn = (x + .5 - ecx) / rx, (y + .5 - ecy) / ry
            if dxn * dxn + dyn * dyn <= 1 and (cut_below is None or y <= cut_below):
                sh = -0.5 * dxn - 0.9 * dyn
                c = pal["hi"] if sh > .7 else pal["light"] if sh > .25 else pal["mid"] if sh > -.3 else pal["dark"]
                if tint: c = mix(c, tint[0], tint[1])
                cv.put(x, y, c, alpha)

def halo(cv, cx, cy, col, r=15, strength=120):
    g = Canvas()
    for y in range(S):
        for x in range(S):
            d = math.hypot(x + .5 - cx, y + .5 - cy)
            if d < r and cv.get(x, y)[3] == 0:
                a = int(strength * (1 - d / r) ** 1.3)
                if a > 4: g.put(x, y, col, a)
    g.im.alpha_composite(cv.im)
    return g

def face(cv, form, cx, ey, eye, mth, gap=3, brow=(90, 50, 24)):
    """occhi, bocca e guance; le forme brontolone hanno gli occhi socchiusi di base."""
    if form in GRUMPY and eye == "open":
        for ex in (cx - gap - .5, cx + gap - .5):
            ex = int(round(ex)); k = (28, 26, 24)
            cv.put(ex, ey, k); cv.put(ex + 1, ey, k); cv.put(ex, ey + 1, k); cv.put(ex + 1, ey + 1, k)
            cv.put(ex, ey - 1, brow); cv.put(ex + 1, ey - 1, brow); cv.put(ex + 1, ey, (255, 255, 255))
        mouth(cv, cx, ey + 3, mth if mth != "smile" else "flat")
        return
    eyes(cv, cx + .5, ey, gap, eye); mouth(cv, cx, ey + 3, mth)
    if eye not in ("swirl", "angry") and form not in GRUMPY: blush(cv, int(cx), ey + 2, gap)

# ---------------------------------------------------------------- forme
def draw_form(form, eye="open", mth="smile", sq=1.0, dy=0, dx=0, extras=(), glow=False, frame=0, arm=0):
    cv = Canvas()
    tint = SICK if "sick" in extras else None
    cx = 16 + dx; base = GROUND + dy
    if form == "mokko":
        cy, rx, ry = body(cv, "moss", MOSS, cx, base, 7.5, 6.8, sq, tint, seed=3)
        top = base - 2 * ry
        g = (92, 160, 70); l = (150, 200, 96)
        for yy in range(int(top) - 2, int(top) + 1): cv.put(cx, yy, g)
        cv.put(cx - 1, top - 3, l); cv.put(cx - 2, top - 3, l); cv.put(cx + 1, top - 3 - arm, l)
        ey = int(round(base - ry * 1.05)); gap = 3
        outline(cv)
        eyes(cv, cx + .5, ey, gap, eye); mouth(cv, cx, ey + 3, mth)
        if eye not in ("swirl", "angry"): blush(cv, int(cx), ey + 2, gap)
    elif form == "mokkun":
        # piedini
        for fx in (cx - 4, cx + 3):
            cv.put(fx, base, MOSS["dark"]); cv.put(fx + 1, base, MOSS["dark"])
        cy, rx, ry = body(cv, "moss", MOSS, cx, base - 1, 9, 8.2, sq, tint, seed=5)
        top = base - 1 - 2 * ry
        g = (84, 150, 62); l = (150, 204, 100); ld = (112, 176, 80)
        for yy in range(int(top) - 3, int(top) + 1): cv.put(cx, yy, g)
        # due foglioline
        for i, (ox, oy) in enumerate([(-1, 0), (-2, 0), (-3, -1), (-4, -1), (-2, -1), (-3, 0)]):
            cv.put(cx + ox, top - 3 + oy, l if i % 2 else ld)
        for i, (ox, oy) in enumerate([(1, 0), (2, 0), (3, -1), (4, -1), (2, -1), (3, 0)]):
            cv.put(cx + ox, top - 3 + oy - arm, l if i % 2 else ld)
        ey = int(round(base - 1 - ry * 1.05)); gap = 3
        outline(cv)
        eyes(cv, cx + .5, ey, gap, eye); mouth(cv, cx, ey + 3, mth)
        if eye not in ("swirl", "angry"): blush(cv, int(cx), ey + 2, gap)
    elif form == "hotaruppi":
        # ali traslucide (dietro)
        wing, wedge = (214, 244, 240), (150, 200, 200)
        flap = arm
        wc = Canvas()
        for side in (-1, 1):
            wx, wy = cx + side * 10, base - 13 - flap
            for y in range(S):
                for x in range(S):
                    if ((x + .5 - wx) / 3.2) ** 2 + ((y + .5 - wy) / 4.6) ** 2 <= 1:
                        wc.put(x, y, wing)
        outline(wc, wedge)
        for y in range(S):
            for x in range(S):
                q = wc.get(x, y)
                if q[3]: cv.put(x, y, q[:3], 200 if q[:3] == wing else 255)
        for fx in (cx - 4, cx + 3):
            cv.put(fx, base, TEAL["dark"]); cv.put(fx + 1, base, TEAL["dark"])
        cy, rx, ry = body(cv, "moss", TEAL, cx, base - 1, 10, 9, sq, tint, seed=7)
        # pancia luminosa
        bell, bell2 = ((255, 252, 180), (250, 236, 120)) if glow else ((240, 232, 130), (214, 206, 96))
        for y in range(int(base - 8), int(base - 1)):
            for x in range(int(cx - 5), int(cx + 5)):
                e = ((x + .5 - cx) / 4.0) ** 2 + ((y + .5 - (base - 4.5)) / 3.0) ** 2
                if e <= 1 and cv.get(x, y)[3]:
                    cv.put(x, y, bell if e < 0.55 else bell2)
        top = base - 1 - 2 * ry
        # antenne con punte luminose
        tip = (250, 250, 150) if glow else (226, 230, 120)
        for i in range(4):
            cv.put(cx - 2 - i // 2, top - i, (40, 60, 50)); cv.put(cx + 2 + i // 2, top - i - arm * (i > 1), (40, 60, 50))
        outline(cv)
        cv.put(cx - 4, top - 4, tip); cv.put(cx - 5, top - 4, tip); cv.put(cx + 4, top - 4 - arm, tip); cv.put(cx + 5, top - 4 - arm, tip)
        ey = int(round(base - 1 - ry * 1.15)); gap = 3
        eyes(cv, cx + .5, ey, gap, eye); mouth(cv, cx, ey + 3, mth)
        if eye not in ("swirl", "angry"): blush(cv, int(cx), ey + 2, gap)
        if glow:   # alone
            g = Canvas()
            for y in range(S):
                for x in range(S):
                    d = math.hypot(x + .5 - cx, y + .5 - (base - 3))
                    if d < 15 and cv.get(x, y)[3] == 0:
                        a = int(120 * (1 - d / 15) ** 1.3)
                        if a > 4: g.put(x, y, (240, 250, 150), a)
            g.im.alpha_composite(cv.im); cv = g
    elif form == "kinopon":
        for fx in (cx - 4, cx + 3):
            cv.put(fx, base, STEM["dark"]); cv.put(fx + 1, base, STEM["dark"])
        # gambo / corpo
        cy, rx, ry = body(cv, "stem", STEM, cx, base - 1, 7, 7, sq, tint, speckle=False)
        # muschio alla base
        for x in range(int(cx - 7), int(cx + 8)):
            if cv.get(x, base - 1)[3]: cv.put(x, base - 1, MOSS["mid"] if x % 2 else MOSS["light"])
        top = base - 1 - 2 * ry
        # cappello
        capc = Canvas()
        ccx, ccy = cx, top + 1
        for y in range(S):
            for x in range(S):
                dxn, dyn = (x + .5 - ccx) / 11.5, (y + .5 - ccy) / 7
                if dxn * dxn + dyn * dyn <= 1 and y <= ccy + 1:
                    sh = -0.5 * dxn - 0.9 * dyn
                    c = CAP["hi"] if sh > .7 else CAP["light"] if sh > .25 else CAP["mid"] if sh > -.3 else CAP["dark"]
                    if tint: c = mix(c, tint[0], tint[1])
                    capc.put(x, y, c)
        for (sx, sy) in [(-6, -3), (-5, -3), (-6, -2), (1, -5), (2, -5), (1, -4), (6, -2), (7, -2), (-2, -1), (4, -4)]:
            if capc.get(ccx + sx, ccy + sy)[3]: capc.put(ccx + sx, ccy + sy, (250, 246, 236))
        # bordo inferiore del cappello
        for x in range(int(ccx - 11), int(ccx + 12)):
            if capc.get(x, int(ccy + 1))[3]: capc.put(x, int(ccy + 1), CAP["dark"])
        cv.im.alpha_composite(capc.im, (0, -arm))
        outline(cv)
        ey = int(round(base - 1 - ry * 0.95)); gap = 3
        eyes(cv, cx + .5, ey, gap, eye); mouth(cv, cx, ey + 3, mth)
        if eye not in ("swirl", "angry"): blush(cv, int(cx), ey + 2, gap)
    elif form == "karepachi":
        for fx in (cx - 4, cx + 3):
            cv.put(fx, base, LEAF["dark"]); cv.put(fx + 1, base, LEAF["dark"])
        cy, rx, ry = body(cv, "leaf", LEAF, cx, base - 1, 9, 11, sq, tint, speckle=False)
        top = base - 1 - 2 * ry
        # nervatura centrale e laterali
        vein = (120, 66, 32)
        ey0 = int(round(base - 1 - ry * 0.95))
        for y in list(range(int(top) + 2, ey0 - 3)) + list(range(ey0 + 6, int(base) - 2)):
            if cv.get(int(cx), y)[3]: cv.put(cx, y, vein)
        for k in range(2):
            yy = int(ey0 + 8 + k * 3)
            for i in range(1, 4):
                if cv.get(cx - i, yy - i // 2)[3]: cv.put(cx - i, yy - i // 2, vein)
                if cv.get(cx + i, yy - i // 2)[3]: cv.put(cx + i, yy - i // 2, vein)
        # picciolo arricciato
        for i, (ox, oy) in enumerate([(0, -1), (1, -2), (2, -2), (3, -1)]): cv.put(cx + ox, top + oy - arm * (i > 1), (96, 56, 26))
        # macchie secche
        for (sx, sy) in [(-6, 8), (5, 7), (-4, 19)]:
            if cv.get(cx + sx, top + sy)[3]: cv.put(cx + sx, top + sy, LEAF["dark"])
        outline(cv, (40, 26, 16))
        ey = int(round(base - 1 - ry * 0.95)); gap = 3
        e = eye if eye != "open" else "grump"
        if e == "grump":   # occhi socchiusi brontoloni
            for ex in (cx - gap - .5, cx + gap - .5):
                ex = int(round(ex)); cv.put(ex, ey, (28, 26, 24)); cv.put(ex + 1, ey, (28, 26, 24)); cv.put(ex, ey + 1, (28, 26, 24)); cv.put(ex + 1, ey + 1, (28, 26, 24))
                cv.put(ex, ey - 1, (90, 50, 24)); cv.put(ex + 1, ey - 1, (90, 50, 24))
                cv.put(ex + 1, ey, (255, 255, 255))
        else:
            eyes(cv, cx + .5, ey, gap, e)
        mouth(cv, cx, ey + 3, mth if mth != "smile" else "flat")
    # ---------------- linea del ruscello
    elif form == "puru":            # cucciolo: goccia d'acqua
        cy, rx, ry = body(cv, "leaf", WATER, cx, base, 7.5, 8, sq, tint, speckle=False)
        top = base - 2 * ry
        outline(cv, (30, 52, 92))
        cv.put(cx - 4, base - 9, (255, 255, 255)); cv.put(cx - 4, base - 10, (255, 255, 255)); cv.put(cx - 3, base - 11, (230, 246, 255))
        face(cv, form, cx, int(round(base - ry * 0.85)), eye, mth)
    elif form == "pururin":         # giovane: goccia con cappellino di ninfea
        feet(cv, cx, base, WATER["dark"])
        cy, rx, ry = body(cv, "leaf", WATER, cx, base - 1, 9, 9.6, sq, tint, speckle=False)
        top = base - 1 - 2 * ry
        fill_ellipse(cv, cx + 1, top + 3 - arm, 6.5, 2.2, LILY, tint=tint)
        cv.put(cx + 1, top + 2 - arm, LILY["dark"]); cv.put(cx + 2, top + 3 - arm, LILY["dark"])   # tacca della foglia
        outline(cv, (30, 52, 92))
        cv.put(cx - 5, base - 11, (255, 255, 255)); cv.put(cx - 5, base - 12, (255, 255, 255))
        face(cv, form, cx, int(round(base - 1 - ry * 0.8)), eye, mth)
    elif form == "kawappi":         # adulto, cura ottima: spirito ranocchio del ruscello
        feet(cv, cx, base, AQUA["dark"], wide=6)
        cy, rx, ry = body(cv, "stem", AQUA, cx, base - 1, 11.5, 8, sq, tint, speckle=False)
        top = base - 1 - 2 * ry
        for ox in (-5, 5):          # bozzi degli occhi
            fill_ellipse(cv, cx + ox, top + 2, 3.4, 3, AQUA, tint=tint)
        fill_ellipse(cv, cx, base - 4, 6.5, 3.2, dict(dark=(200, 230, 200), mid=(214, 240, 210), light=(228, 246, 222), hi=(240, 252, 236)), tint=tint)   # pancia
        fill_ellipse(cv, cx + 6, top - 1 - arm, 5, 1.8, LILY, tint=tint)    # ninfea sulla testa
        outline(cv)
        cv.put(cx + 7, top - 3 - arm, (220, 240, 255)); cv.put(cx + 7, top - 4 - arm, (160, 210, 250))   # gocciolina
        ey = int(round(top + 2))
        face(cv, form, cx, ey, eye, mth, gap=5)
    elif form == "hasupon":         # adulto, cura normale: spirito fiore di loto
        feet(cv, cx, base, SPROUT["dark"])
        cy, rx, ry = body(cv, "stem", SPROUT, cx, base - 1, 8, 7.5, sq, tint, speckle=False)
        top = base - 1 - 2 * ry
        outline(cv, (70, 40, 56))
        # petali di loto separati, dal fondo al davanti, ognuno con il suo contorno
        crown = Canvas()
        for (ox, oy, prx, pry, tilt) in [(-7, 1, 3, 4.6, -1), (7, 1, 3, 4.6, 1), (-3.5, -1, 3, 5.4, -0.5), (3.5, -1, 3, 5.4, 0.5), (0, -2, 3.2, 6, 0)]:
            p = Canvas()
            pcx, pcy = cx + ox, top + oy - arm
            for y in range(S):
                for x in range(S):
                    dyn = (y + .5 - pcy) / pry
                    narrow = 1 - 0.75 * max(0.0, -dyn)          # petalo a punta verso l'alto
                    dxn = (x + .5 - pcx - tilt * (pcy - y - .5) * 0.35) / (prx * max(narrow, 0.15))
                    if dxn * dxn + dyn * dyn <= 1 and y <= top + 2:
                        sh = -0.6 * dxn - 0.7 * dyn
                        c = LOTUS["hi"] if sh > .6 else LOTUS["light"] if sh > .05 else LOTUS["mid"]
                        if tint: c = mix(c, tint[0], tint[1])
                        p.put(x, y, c)
            outline(p, LOTUS["dark"])
            crown.im.alpha_composite(p.im)
        for x in range(int(cx) - 2, int(cx) + 3): crown.put(x, top + 1 - arm, (250, 222, 100))   # cuore giallo
        crown.put(cx, top - arm, (255, 240, 160))
        cv.im.alpha_composite(crown.im)
        face(cv, form, cx, int(round(base - 1 - ry * 0.95)), eye, mth)
    elif form == "doromochi":       # adulto, trascurato: fango brontolone
        cy, rx, ry = body(cv, "moss", MUD, cx, base, 11.5, 7, sq, tint, seed=11)
        top = base - 2 * ry
        for (ox, oy) in [(-9, 1), (-8, 2), (7, 1), (8, 2), (8, 3), (-2, 1)]:     # colature
            cv.put(cx + ox, base - 4 + oy, MUD["dark"])
        for i, (ox, oy) in enumerate([(2, 0), (3, -1), (4, -2), (5, -3), (4, -3)]): cv.put(cx + ox, top + 1 + oy - arm * (i > 2), (96, 70, 40))   # rametto
        outline(cv, (40, 28, 18))
        cv.put(cx - 6, top + 3, MUD["hi"]); cv.put(cx - 5, top + 3, MUD["hi"])
        face(cv, form, cx, int(round(base - ry * 1.0)), eye, mth, gap=4, brow=(60, 40, 26))
    # ---------------- linea della roccia
    elif form == "koro":            # cucciolo: sassolino
        cy, rx, ry = body(cv, "stem", STONE, cx, base, 7.8, 6.2, sq, tint, seed=13)
        top = base - 2 * ry
        for (ox, oy) in [(-1, 0), (0, -1), (1, 0), (0, 0)]: cv.put(cx + ox - 3, top + 1 + oy, MOSS["light"])   # ciuffo di muschio
        outline(cv)
        face(cv, form, cx, int(round(base - ry * 1.0)), eye, mth)
    elif form == "korokko":         # giovane: sasso con una scheggia di cristallo
        feet(cv, cx, base, STONE["dark"])
        cy, rx, ry = body(cv, "stem", STONE, cx, base - 1, 9.5, 7.8, sq, tint, seed=17)
        top = base - 1 - 2 * ry
        for row in range(5):        # scheggia di cristallo
            for x in range(-(2 - row // 2), 3 - row // 2):
                if abs(x) <= 2 - row // 2:
                    cv.put(cx + 2 + x, top + 1 - row - arm, CRYST["light"] if x < 0 else CRYST["mid"])
        cv.put(cx + 2, top - 4 - arm, CRYST["hi"])
        outline(cv)
        face(cv, form, cx, int(round(base - 1 - ry * 0.95)), eye, mth)
    elif form == "kirarin":         # adulto, cura ottima: spirito di cristallo
        feet(cv, cx, base, CRYST["dark"])
        cy, rx, ry = body(cv, "stem", CRYST, cx, base - 1, 10, 8.5, sq, tint, speckle=False)
        top = base - 1 - 2 * ry
        for (ox, h, w) in [(-5, 5, 2), (0, 8, 2), (5, 5, 2)]:     # corona di cristalli
            for row in range(h):
                ww = max(0, w - row * w // h)
                for x in range(-ww, ww + 1):
                    cv.put(cx + ox + x, top + 2 - row - (arm if ox == 0 else 0), CRYST["hi"] if x < 0 else CRYST["light"])
        for (x, y) in [(cx - 6, base - 9), (cx + 5, base - 6), (cx - 3, base - 4)]:   # sfaccettature
            cv.put(x, y, CRYST["hi"]); cv.put(x + 1, y + 1, CRYST["dark"])
        outline(cv, (44, 30, 80))
        face(cv, form, cx, int(round(base - 1 - ry * 1.0)), eye, mth)
        if glow: cv = halo(cv, cx, base - 9, GLOWERS["kirarin"])
    elif form == "iwamaru":         # adulto, cura normale: masso tondo con muschio e fiorellino
        feet(cv, cx, base, STONE["dark"], wide=5)
        cy, rx, ry = body(cv, "stem", STONE, cx, base - 1, 11.5, 9.5, sq, tint, seed=19)
        top = base - 1 - 2 * ry
        fill_ellipse(cv, cx - 1, top + 2, 8, 3, MOSS, cut_below=int(top + 3), tint=tint)    # cappa di muschio
        for (x, y, c) in [(0, -1, (250, 250, 250)), (-1, 0, (250, 250, 250)), (1, 0, (250, 250, 250)), (0, 1, (250, 250, 250)), (0, 0, (250, 210, 80))]:
            cv.put(cx + 5 + x, top + y - arm, c)
        outline(cv)
        face(cv, form, cx, int(round(base - 1 - ry * 0.9)), eye, mth)
    elif form == "sabikko":         # adulto, trascurato: sasso arrugginito brontolone
        feet(cv, cx, base, RUST["dark"])
        cy, rx, ry = body(cv, "moss", RUST, cx, base - 1, 10, 8.5, sq, tint, seed=23)
        top = base - 1 - 2 * ry
        crk = (80, 40, 26)
        for (x, y) in [(-6, 4), (-5, 5), (-5, 6), (-4, 7), (5, 3), (6, 4), (5, 5)]: cv.put(cx + x, top + y, crk)   # crepe
        for i, (ox, oy) in enumerate([(-2, 0), (-3, -1), (-3, -2), (-4, -3)]): cv.put(cx + ox, top + oy - arm * (i > 1), (90, 60, 36))  # stecchino secco
        outline(cv, (48, 24, 16))
        face(cv, form, cx, int(round(base - 1 - ry * 0.95)), eye, mth, brow=(80, 40, 26))
    # effetti
    if "tear" in extras: tear(cv, 10 + dx, 17 + dy)
    body_pal = {"mokko": MOSS, "mokkun": MOSS, "hotaruppi": TEAL, "kinopon": STEM, "karepachi": LEAF,
                "puru": WATER, "pururin": WATER, "kawappi": AQUA, "hasupon": SPROUT, "doromochi": MUD,
                "koro": STONE, "korokko": STONE, "kirarin": CRYST, "iwamaru": STONE, "sabikko": RUST}.get(form, MOSS)
    for ex in extras:
        if ex.startswith("paw"):          # zampetta che gratta la testa: paw0 / paw1
            k = int(ex[3:])
            py = int(top + 4 - k)
            # bordo destro della testa su quella riga (contorno scuro, ignorando le ali)
            edge = max([x for x in range(int(cx), min(S, int(cx) + 13)) if cv.get(x, py)[:3] == OUT[:3] and cv.get(x, py)[3]] or [int(cx) + 6])
            px = edge - 1 + k
            ring = [(px - 1, py), (px + 2, py), (px, py - 1), (px + 1, py - 1), (px - 1, py + 1), (px + 2, py + 1), (px, py + 2), (px + 1, py + 2)]
            for (x, y) in ring: cv.put(x, y, OUT)
            for (x, y) in [(px, py), (px + 1, py), (px, py + 1), (px + 1, py + 1)]: cv.put(x, y, body_pal["light"])
            cv.put(px, py, body_pal["hi"])
        if ex == "question":
            q = (250, 246, 236); qs = (70, 70, 110)
            pts = [(0, 0), (1, 0), (2, 0), (3, 1), (3, 2), (2, 3), (1, 4), (1, 5), (1, 7)]
            for (x, y) in pts: cv.put(3 + x, 2 + y + 1, qs)
            for (x, y) in pts: cv.put(3 + x, 2 + y, q)
        if ex.startswith("note"):          # nota musicale: note0 (sinistra) / note1 (destra)
            k = int(ex[4:]); nx, ny = (3, 6) if k == 0 else (25, 4)
            nc, ns = (250, 236, 150), (90, 70, 40)
            pts = [(0, 4), (1, 4), (0, 5), (1, 5), (2, 0), (2, 1), (2, 2), (2, 3), (2, 4), (3, 0), (4, 1)]
            for (x, y) in pts: cv.put(nx + x, ny + y + 1, ns)
            for (x, y) in pts: cv.put(nx + x, ny + y, nc)
        if ex == "spray":
            for (x, y) in [(8, 0), (10, -1), (9, 2), (12, 1), (11, 3), (13, -1), (14, 2)]:
                cv.put(cx + x, base - 9 + y, (200, 232, 250)); 
            for (x, y) in [(10, 1), (12, 0)]: cv.put(cx + x, base - 9 + y, (255, 255, 255))
    if "sweat" in extras: sweat(cv, 24 + dx, 12 + dy)
    if "bubbles" in extras:
        rnd = random.Random(frame * 7 + 1)
        for _ in range(5):
            bubble(cv, rnd.randrange(5, 26), rnd.randrange(6, 24), rnd.choice((1, 2)))
    return cv.im

# ---------------------------------------------------------------- uovo
def draw_egg(rock=0, crack=0, pop=0):
    cv = Canvas()
    cx, base = 16, GROUND
    if pop:
        # gusci rotti a terra
        for (ox, oy) in [(-7, 0), (-6, 0), (-6, -1), (-5, -1), (5, 0), (6, 0), (6, -1), (7, 0)]:
            cv.put(cx + ox, base + oy, ACORN["mid"])
        outline(cv)
        return cv.im
    body(cv, "acorn", ACORN, cx + rock, base, 7, 8, 1.0, speckle=False)
    # cappello della ghianda con muschio
    ccy = base - 13
    for y in range(S):
        for x in range(S):
            dxn, dyn = (x + .5 - (cx + rock)) / 8.2, (y + .5 - ccy) / 4.5
            if dxn * dxn + dyn * dyn <= 1 and y <= ccy + 2:
                c = ACAP["mid"] if (x + y) % 2 else ACAP["light"]
                if (x * 3 + y * 5) % 7 == 0: c = ACAP["dark"]
                if y < ccy - 1 and (x * 5 + y) % 4 == 0: c = MOSS["light"]
                cv.put(x, y, c)
    for yy in range(int(ccy) - 6, int(ccy) - 3): cv.put(cx + rock, yy, ACAP["dark"])
    cv.put(cx + rock + 1, ccy - 6, MOSS["light"]); cv.put(cx + rock + 2, ccy - 6, MOSS["light"])
    outline(cv)
    # crepe
    crk = (50, 30, 16)
    paths = [[(0, -6), (1, -5), (0, -4), (1, -3)], [(-3, -5), (-2, -4), (-3, -3), (-2, -2), (-1, -2)], [(3, -4), (2, -3), (3, -2), (4, -1)], [(-1, -1), (0, 0), (1, -1), (2, 0)]]
    for i in range(min(crack, len(paths))):
        for (ox, oy) in paths[i]: cv.put(cx + rock + ox, base - 6 + oy + 3, crk)
    if crack >= 4:   # luce dalle crepe
        for (ox, oy) in [(0, -5), (-2, -3), (3, -3)]: cv.put(cx + rock + ox, base - 6 + oy + 3, (250, 240, 170))
    return cv.im

# ---------------------------------------------------------------- oggetti
def obj_canvas(w, h): return Canvas(w, h)

def draw_poop(frame):
    cv = obj_canvas(16, 16); c1, c2, c3 = (110, 78, 50), (140, 102, 66), (170, 130, 88)
    rows = [(5, 11, 14), (6, 10, 12), (7, 9, 10), (8, 8, 8)]
    for (x0, x1, y) in [(3, 12, 14), (4, 11, 13), (5, 10, 12), (5, 10, 11), (6, 9, 10), (7, 8, 9)]:
        for x in range(x0, x1 + 1): cv.put(x, y, c2 if (x + y) % 3 else c1)
    cv.put(6, 12, c3); cv.put(7, 10, c3); cv.put(5, 13, c3)
    outline(cv, (50, 36, 24))
    # puzzette
    g = (150, 170, 90)
    off = frame % 2
    for (x, y) in [(4, 6), (3, 5), (4, 4), (11, 5), (12, 4), (11, 3)]: cv.put(x, y - off, g, 200)
    return cv.im

def draw_ball():
    cv = obj_canvas(12, 12)
    for y in range(12):
        for x in range(12):
            d = math.hypot(x + .5 - 6, y + .5 - 6)
            if d <= 4.6:
                sh = -(x - 6) * .5 - (y - 6) * .8
                c = (250, 120, 110) if sh > 1 else (226, 74, 70) if sh > -1.5 else (170, 44, 50)
                if 5 <= y <= 6: c = (250, 240, 220)
                cv.put(x, y, c)
    cv.put(4, 3, (255, 255, 255))
    outline(cv)
    return cv.im

def draw_food(kind):
    cv = obj_canvas(16, 16)
    if kind == "berry":     # mora di bosco
        for (x, y) in [(6, 7), (8, 7), (10, 7), (5, 9), (7, 9), (9, 9), (11, 9), (6, 11), (8, 11), (10, 11), (7, 13), (9, 13)]:
            for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)): cv.put(x + dx, y + dy, (120, 40, 120) if (dx + dy) else (190, 90, 190))
        for (x, y) in [(8, 5), (7, 4), (9, 4), (10, 5), (6, 5)]: cv.put(x, y, (90, 160, 70))
    elif kind == "acorn":   # biscotto-ghianda
        for y in range(16):
            for x in range(16):
                if ((x + .5 - 8) / 4.5) ** 2 + ((y + .5 - 10) / 4.5) ** 2 <= 1: cv.put(x, y, ACORN["light"] if x < 8 else ACORN["mid"])
                if ((x + .5 - 8) / 5.2) ** 2 + ((y + .5 - 6.5) / 2.4) ** 2 <= 1 and y <= 7: cv.put(x, y, ACAP["mid"] if (x + y) % 2 else ACAP["light"])
        cv.put(8, 3, ACAP["dark"]); cv.put(8, 2, ACAP["dark"])
    elif kind == "dew":     # goccia di rugiada (bevanda) su foglia
        for (x0, x1, y) in [(3, 12, 12), (4, 11, 13), (5, 10, 14), (2, 13, 11)]:
            for x in range(x0, x1 + 1): cv.put(x, y, (110, 170, 80))
        for y in range(16):
            for x in range(16):
                if ((x + .5 - 8) / 3.4) ** 2 + ((y + .5 - 8) / 3.6) ** 2 <= 1 or (y in (3, 4) and x in (8,)) or (y == 5 and 7 <= x <= 9):
                    cv.put(x, y, (150, 210, 250) if x < 8 else (110, 180, 240))
        cv.put(7, 6, (255, 255, 255))
    elif kind == "medicine":   # boccetta di erbe
        for y in range(6, 15):
            for x in range(4, 12): cv.put(x, y, (120, 200, 160) if x < 8 else (90, 170, 140))
        for x in range(6, 10): cv.put(x, 5, (230, 230, 230)); cv.put(x, 4, (160, 110, 70)); cv.put(x, 3, (160, 110, 70))
        for x in range(5, 11): cv.put(x, 9, (250, 250, 250))
        cv.put(7, 10, (220, 60, 60)); cv.put(8, 10, (220, 60, 60)); cv.put(7, 11, (220, 60, 60)); cv.put(8, 11, (220, 60, 60))
        cv.put(6, 11, (220, 60, 60)); cv.put(9, 11, (220, 60, 60)); cv.put(7, 12, (220, 60, 60)); cv.put(8, 12, (220, 60, 60))
    outline(cv)
    return cv.im

def draw_shower(frame):
    cv = obj_canvas(24, 24)
    metal, md, ml = (180, 190, 200), (120, 130, 145), (225, 232, 240)
    # manico
    for i in range(8): cv.put(16 + i // 2, 2 + i, md if i % 2 else metal); cv.put(17 + i // 2, 2 + i, metal)
    # testa
    for y in range(9, 14):
        for x in range(4, 18):
            if ((x + .5 - 11) / 7) ** 2 + ((y + .5 - 11.5) / 2.6) ** 2 <= 1: cv.put(x, y, ml if y < 11 else metal)
    for x in range(6, 17, 2): cv.put(x, 13, md)
    outline(cv, (60, 66, 80))
    # acqua
    rnd = random.Random(frame)
    for k in range(9):
        x = 6 + k * 1.3 + rnd.random(); y0 = 15 + (frame * 3 + k * 2) % 6
        cv.put(x, y0, (150, 210, 250), 220); cv.put(x, y0 + 1, (110, 180, 240), 200)
    return cv.im

def draw_zzz(frame):
    cv = obj_canvas(16, 16); col, sh = (240, 240, 255), (70, 70, 110)
    def z(x, y, s):
        pts = [(x + i, y) for i in range(s)] + [(x + i, y + s - 1) for i in range(s)] + [(x + s - 1 - i, y + i) for i in range(1, s - 1)]
        for (px, py) in pts: cv.put(px, py + 1, sh)
        for (px, py) in pts: cv.put(px, py, col)
    z(0, 9 - frame, 5); z(6, 3 - frame, 6)
    if frame >= 1: z(12, 0, 4)
    return cv.im

def draw_heart(frame):
    cv = obj_canvas(12, 12); c = (240, 90, 110); h = (255, 170, 180)
    pts = [(3, 3), (4, 3), (7, 3), (8, 3), (2, 4), (3, 4), (4, 4), (5, 4), (6, 4), (7, 4), (8, 4), (9, 4)] + [(x, 5) for x in range(2, 10)] + [(x, 6) for x in range(3, 9)] + [(x, 7) for x in range(4, 8)] + [(5, 8), (6, 8)]
    for (x, y) in pts: cv.put(x, y - frame, c)
    cv.put(3, 4 - frame, h)
    outline(cv, (110, 30, 50))
    return cv.im

def draw_falling(kind):
    cv = obj_canvas(12, 12)
    if kind == "leaf":
        for y in range(12):
            for x in range(12):
                if abs(x - 6) + abs(y - 6) * .8 <= 4.3 and (x - y) > -6: cv.put(x, y, (220, 150, 60) if x < 6 else (200, 110, 40))
        for i in range(4): cv.put(4 + i, 8 - i, (140, 70, 30))
        cv.put(3, 9, (110, 60, 30))
    else:  # ghianda
        for y in range(12):
            for x in range(12):
                if ((x + .5 - 6) / 3.4) ** 2 + ((y + .5 - 7.5) / 3.4) ** 2 <= 1: cv.put(x, y, ACORN["light"] if x < 6 else ACORN["mid"])
                if ((x + .5 - 6) / 4) ** 2 + ((y + .5 - 4.5) / 1.8) ** 2 <= 1 and y <= 5: cv.put(x, y, ACAP["mid"])
        cv.put(6, 2, ACAP["dark"])
    outline(cv)
    return cv.im

def draw_icon(kind):
    """icone 16x16 per il menu (forme semplici, leggibili)."""
    if kind == "feed": return draw_food("acorn")
    if kind == "medicine": return draw_food("medicine")
    cv = obj_canvas(16, 16)
    if kind == "clean":
        im = draw_shower(0).resize((16, 16), Image.NEAREST); return im
    if kind == "play":
        im = draw_ball(); cv.im.alpha_composite(im, (2, 2)); return cv.im
    if kind == "stats":
        for i, h in enumerate((5, 9, 7)):
            for y in range(14 - h, 14):
                for x in range(2 + i * 4, 5 + i * 4): cv.put(x, y, (120, 190, 120) if i != 1 else (240, 200, 90))
        outline(cv)
    if kind == "light":   # notte / luna
        for y in range(16):
            for x in range(16):
                if math.hypot(x + .5 - 8, y + .5 - 8) <= 5.5 and math.hypot(x + .5 - 10.5, y + .5 - 6) > 4.5: cv.put(x, y, (250, 230, 140))
        outline(cv)
    if kind == "goodbye":  # manina che saluta
        for (x, y) in [(6, 4), (6, 5), (8, 3), (8, 4), (8, 5), (10, 4), (10, 5), (11, 7), (12, 6)] + [(x, y) for y in range(6, 12) for x in range(5, 11)]:
            cv.put(x, y, (240, 200, 160))
        outline(cv)
    if kind == "egg":
        im = draw_egg().resize((16, 16), Image.NEAREST); return im
    return cv.im

# ---------------------------------------------------------------- animazioni
def anims_for(form):
    A = {}
    A["idle"] = dict(fps=3, loop=True, frames=[draw_form(form, "open", "smile", 1.0), draw_form(form, "open", "smile", 0.96, dy=0),
                                             draw_form(form, "open", "smile", 1.0), draw_form(form, "blink", "smile", 1.0)])
    A["walk"] = dict(fps=8, loop=True, frames=[draw_form(form, "look_r", "smile", 0.92), draw_form(form, "look_r", "smile", 1.04, dy=-1),
                                             draw_form(form, "look_r", "smile", 1.06, dy=-2, arm=1), draw_form(form, "look_r", "smile", 0.98, dy=-1)])
    A["eat"] = dict(fps=6, loop=True, frames=[draw_form(form, "open", "open", 1.02), draw_form(form, "happy", "chew", 0.95),
                                            draw_form(form, "open", "open", 1.02), draw_form(form, "happy", "chew", 0.95)])
    A["sleep"] = dict(fps=2, loop=True, frames=[draw_form(form, "closed", "flat", 0.94, glow=(form in GLOWERS)),
                                              draw_form(form, "closed", "flat", 0.98, glow=(form in GLOWERS))])
    A["happy"] = dict(fps=8, loop=True, frames=[draw_form(form, "happy", "big", 0.9), draw_form(form, "happy", "big", 1.08, dy=-3, arm=1),
                                              draw_form(form, "happy", "big", 1.05, dy=-5, arm=1), draw_form(form, "happy", "big", 1.0, dy=-2)])
    A["sad"] = dict(fps=2, loop=True, frames=[draw_form(form, "sad", "frown", 0.96, extras=("tear",)), draw_form(form, "sad", "frown", 0.98)])
    A["sick"] = dict(fps=2, loop=True, frames=[draw_form(form, "swirl", "wavy", 0.95, extras=("sick", "sweat")), draw_form(form, "swirl", "wavy", 0.97, dx=1, extras=("sick",))])
    A["angry"] = dict(fps=6, loop=True, frames=[draw_form(form, "angry", "frown", 0.95, dx=-1), draw_form(form, "angry", "frown", 0.95, dx=1)])
    A["bathe"] = dict(fps=6, loop=True, frames=[draw_form(form, "closed", "smile", 0.95, dx=-1, extras=("bubbles",), frame=i) if i % 2 == 0 else
                                              draw_form(form, "happy", "smile", 1.0, dx=1, extras=("bubbles",), frame=i) for i in range(4)])
    A["wave"] = dict(fps=4, loop=True, frames=[draw_form(form, "happy", "smile", 1.0, arm=0), draw_form(form, "happy", "smile", 1.0, arm=2),
                                             draw_form(form, "open", "smile", 1.0, arm=0), draw_form(form, "happy", "smile", 1.0, arm=2)])
    A["look"] = dict(fps=1, loop=False, frames=[draw_form(form, "look_l", "flat"), draw_form(form, "open", "flat"), draw_form(form, "look_r", "flat")])
    # gesti da fermo (seconda serie)
    def e(s):   # Karepachi tiene sempre gli occhi socchiusi brontoloni
        return "open" if form in GRUMPY and s in ("happy", "look_l", "look_r") else s
    A["yawn"] = dict(fps=4, loop=False, frames=[draw_form(form, "open", "smile", 1.0), draw_form(form, "closed", "yawn", 1.04),
                                              draw_form(form, "closed", "yawn", 1.07, extras=("tear",)), draw_form(form, "blink", "smile", 1.0)])
    A["stretch"] = dict(fps=4, loop=False, frames=[draw_form(form, "open", "smile", 1.0), draw_form(form, "closed", "smile", 1.1, arm=1),
                                                 draw_form(form, "closed", "open", 1.18, arm=2), draw_form(form, e("happy"), "smile", 0.96)])
    A["sit"] = dict(fps=2, loop=True, frames=[draw_form(form, "open", "smile", 0.86), draw_form(form, "open", "smile", 0.89)])
    A["sneeze"] = dict(fps=5, loop=False, frames=[draw_form(form, "squint", "open", 1.06),
                                                draw_form(form, "closed", "big", 0.9, dx=-1, extras=("spray",)),
                                                draw_form(form, "open", "flat", 1.0)])
    A["scratch"] = dict(fps=4, loop=True, frames=[draw_form(form, e("look_l"), "flat", 1.0, extras=("paw0", "question")), draw_form(form, e("look_l"), "wavy", 0.98, extras=("paw1", "question")),
                                                draw_form(form, e("look_l"), "flat", 1.0, extras=("paw0",)), draw_form(form, e("look_l"), "wavy", 0.98, extras=("paw1", "question"))])
    A["dance"] = dict(fps=6, loop=True, frames=[draw_form(form, e("happy"), "smile", 0.95, dx=-2, arm=1, extras=("note0",)), draw_form(form, e("happy"), "big", 1.05, dy=-1),
                                              draw_form(form, e("happy"), "smile", 0.95, dx=2, arm=1, extras=("note1",)), draw_form(form, e("happy"), "big", 1.05, dy=-1)])
    if form in GLOWERS:
        A["glow"] = dict(fps=3, loop=True, frames=[draw_form(form, "open", "smile", 1.0, glow=True), draw_form(form, "open", "smile", 0.97, glow=True)])
    return A

def draw_egg2(kind, rock=0, crack=0, pop=0):
    """uova delle nuove linee: 'river' (sasso di fiume) e 'geode' (geode grezzo)."""
    cv = Canvas(); cx, base = 16, GROUND
    pal = RSTONE if kind == "river" else STONE
    if pop:
        for (ox, oy) in [(-7, 0), (-6, 0), (-6, -1), (-5, -1), (5, 0), (6, 0), (6, -1), (7, 0)]: cv.put(cx + ox, base + oy, pal["mid"])
        if kind == "geode":
            for (ox, oy) in [(-6, -2), (6, -2)]: cv.put(cx + ox, base + oy, CRYST["light"])
        outline(cv); return cv.im
    body(cv, "stem", pal, cx + rock, base, 8, 10, 1.0, speckle=(kind == "geode"), seed=29)
    if kind == "river":   # fasce chiare come sassi levigati dall'acqua
        for y in (base - 13, base - 7):
            for x in range(cx + rock - 7, cx + rock + 8):
                if cv.get(x, y)[3]: cv.put(x, y, (214, 228, 240))
    else:                 # bozzi del geode
        for (ox, oy) in [(-4, -15), (3, -12), (-5, -6), (4, -4), (0, -9)]:
            cv.put(cx + rock + ox, base + oy, STONE["dark"]); cv.put(cx + rock + ox + 1, base + oy, STONE["hi"])
    outline(cv)
    crk = (40, 40, 50)
    light = (170, 220, 255) if kind == "river" else CRYST["hi"]
    paths = [[(0, -6), (1, -5), (0, -4), (1, -3)], [(-3, -5), (-2, -4), (-3, -3), (-2, -2), (-1, -2)], [(3, -4), (2, -3), (3, -2), (4, -1)], [(-1, -1), (0, 0), (1, -1), (2, 0)]]
    for i in range(min(crack, len(paths))):
        for (ox, oy) in paths[i]: cv.put(cx + rock + ox, base - 6 + oy, crk)
    if crack >= 4:
        for (ox, oy) in [(0, -5), (-2, -3), (3, -3)]: cv.put(cx + rock + ox, base - 6 + oy, light)
    return cv.im

def egg_anims(kind="acorn"):
    d = draw_egg if kind == "acorn" else (lambda *a, **k: draw_egg2(kind, *a, **k))
    return {
        "idle": dict(fps=2, loop=True, frames=[d(0), d(0)]),
        "wobble": dict(fps=6, loop=True, frames=[d(0), d(-1), d(0), d(1)]),
        "hatch": dict(fps=4, loop=False, frames=[d(0, 1), d(-1, 2), d(1, 3), d(0, 4), d(0, 4), d(pop=1)]),
    }

DESC = {
    "ghiandino": "Uovo: ghianda muschiata. idle, wobble (sta per schiudersi), hatch (si schiude; l'ultimo fotogramma lascia i gusci: sovrapporre Mokko che appare)",
    "mokko": "Cucciolo: pallina di muschio",
    "mokkun": "Giovane: muschio con due foglioline e piedini",
    "hotaruppi": "Adulto, cura ottima: spirito lucciola; 'glow' e 'sleep' hanno l'alone per la notte",
    "kinopon": "Adulto, cura normale: spirito fungo",
    "karepachi": "Adulto, trascurato: foglia secca brontolona (occhi socchiusi di base)",
    "gocciolo": "Uovo della linea del ruscello: sasso di fiume levigato",
    "puru": "Cucciolo: goccia d'acqua",
    "pururin": "Giovane: goccia con un cappellino di ninfea",
    "kawappi": "Adulto, cura ottima: spirito ranocchio del ruscello con la ninfea in testa",
    "hasupon": "Adulto, cura normale: spirito fiore di loto",
    "doromochi": "Adulto, trascurato: fango brontolone con un rametto",
    "geodino": "Uovo della linea della roccia: geode grezzo, dalle crepe esce luce viola",
    "koro": "Cucciolo: sassolino con un ciuffo di muschio",
    "korokko": "Giovane: sasso con una scheggia di cristallo",
    "kirarin": "Adulto, cura ottima: spirito di cristallo; 'glow' e 'sleep' brillano di notte",
    "iwamaru": "Adulto, cura normale: masso tondo con muschio e fiorellino",
    "sabikko": "Adulto, trascurato: sasso arrugginito e crepato, brontolone",
}

LINES = {
    "muschio": {"egg": "ghiandino", "baby": "mokko", "teen": "mokkun", "adult": {"great": "hotaruppi", "normal": "kinopon", "neglected": "karepachi"}},
    "ruscello": {"egg": "gocciolo", "baby": "puru", "teen": "pururin", "adult": {"great": "kawappi", "normal": "hasupon", "neglected": "doromochi"}},
    "roccia": {"egg": "geodino", "baby": "koro", "teen": "korokko", "adult": {"great": "kirarin", "normal": "iwamaru", "neglected": "sabikko"}},
}

def sheet(frames):
    w, h = frames[0].size
    im = Image.new("RGBA", (w * len(frames), h), (0, 0, 0, 0))
    for i, f in enumerate(frames): im.alpha_composite(f, (i * w, 0))
    return im

def build(out):
    os.makedirs(out, exist_ok=True)
    meta = {"version": 1, "frame_size": [S, S], "anchor": [16, 30],
            "facing": "right",
            "notes": "Fogli orizzontali, un fotogramma accanto all'altro. Ancora = punto dei piedi a terra. I personaggi guardano a destra: per andare a sinistra si specchia in orizzontale. Pixel art: scalare solo per interi (2x, 3x) con filtro 'nearest'.",
            "characters": {}, "objects": {}, "icons": {}}
    chars = {"ghiandino": egg_anims(), "gocciolo": egg_anims("river"), "geodino": egg_anims("geode")}
    for line in LINES.values():
        for f in [line["baby"], line["teen"]] + list(line["adult"].values()): chars[f] = anims_for(f)
    meta["lines"] = LINES
    for name, anims in chars.items():
        os.makedirs(f"{out}/characters/{name}", exist_ok=True)
        entry = {"description": DESC[name], "animations": {}}
        for an, a in anims.items():
            path = f"characters/{name}/{an}.png"
            sheet(a["frames"]).save(f"{out}/{path}")
            entry["animations"][an] = {"file": path, "frames": len(a["frames"]), "fps": a["fps"], "loop": a["loop"]}
        meta["characters"][name] = entry
    os.makedirs(f"{out}/objects", exist_ok=True)
    objs = {
        "poop": ([draw_poop(i) for i in range(2)], 2, True, "cacca da cliccare; ancora in basso al centro"),
        "ball": ([draw_ball()], 1, False, "pallina; ruotarla in codice mentre rimbalza"),
        "food_berry": ([draw_food("berry")], 1, False, "cibo: mora di bosco"),
        "food_acorn": ([draw_food("acorn")], 1, False, "cibo: biscotto-ghianda"),
        "food_dew": ([draw_food("dew")], 1, False, "bevanda: goccia di rugiada"),
        "medicine": ([draw_food("medicine")], 1, False, "medicina (boccetta di erbe)"),
        "shower": ([draw_shower(i) for i in range(3)], 8, True, "soffione della doccia con acqua; si trascina col mouse"),
        "zzz": ([draw_zzz(i) for i in range(3)], 2, True, "sopra la testa mentre dorme"),
        "heart": ([draw_heart(i) for i in range(2)], 3, True, "quando è contento o accarezzato"),
        "leaf_falling": ([draw_falling("leaf")], 1, False, "gioco della raccolta: foglia che cade (ruotare in codice)"),
        "acorn_falling": ([draw_falling("acorn")], 1, False, "gioco della raccolta: ghianda che cade"),
    }
    for name, (frames, fps, loop, desc) in objs.items():
        path = f"objects/{name}.png"; sheet(frames).save(f"{out}/{path}")
        w, h = frames[0].size
        meta["objects"][name] = {"file": path, "frame_size": [w, h], "frames": len(frames), "fps": fps, "loop": loop, "description": desc}
    os.makedirs(f"{out}/icons", exist_ok=True)
    for k in ("feed", "clean", "play", "medicine", "stats", "light", "goodbye", "egg"):
        path = f"icons/{k}.png"; draw_icon(k).save(f"{out}/{path}")
        meta["icons"][k] = {"file": path, "size": [16, 16]}
    with open(f"{out}/sprites.json", "w") as f: json.dump(meta, f, indent=2, ensure_ascii=False)
    return meta

if __name__ == "__main__":
    import sys
    build(sys.argv[1] if len(sys.argv) > 1 else "out")
