"""Comportamento sul palco: dove sta Moriko, quando cammina, quale animazione mostra.

Python puro, senza GTK: riceve lo stato del motore (status) e l'ora, produce una "scena"
(cosa disegnare e dove) e le zone cliccabili. Il palco GTK si limita a disegnarla.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .. import lines as lines_mod
from ..state import LIVING_PHASES
from .sprites import SpriteSet

HEADROOM = 16          # pixel dello sprite sopra la testa per zzz e cuori
WANDER_ANIMS = ("idle", "glow")
MIN_WALK = 24          # distanza minima di una passeggiata, in pixel dello sprite
PAUSE = (2.0, 7.0)     # pausa tra una passeggiata e l'altra, secondi
# Gesti da fermo, tra una passeggiata e l'altra: (animazione, durata in secondi).
# "turn" non ha animazione: si gira dall'altra parte.
FIDGETS = {
    "look": ("look", 3.0),     # si guarda intorno: sinistra, centro, destra
    "wave": ("wave", 2.0),     # ti saluta
    "hop": ("happy", 1.2),     # saltello contento
    "doze": ("sleep", 2.6),    # gli si chiudono gli occhi (con gli zzz)
    "huff": ("angry", 1.0),    # sbuffa (Karepachi, o quando è proprio sporco)
    "turn": (None, 0.0),
    "yawn": ("yawn", 1.5),     # sbadiglia (con la lacrimuccia)
    "stretch": ("stretch", 1.2),   # si stiracchia
    "sit": ("sit", 5.0),       # si siede un po' a riposare
    "sneeze": ("sneeze", 0.9), # starnutisce (quando è un po' sporco)
    "scratch": ("scratch", 2.0),   # si gratta la testa, perplesso (quando si annoia)
}
FIDGET_CHANCE = 0.7            # probabilità di un gesto in ogni pausa
FIDGET_DELAY = (0.6, 1.6)      # dopo quanto, dall'inizio della pausa
SHOWER_SECONDS = 1.0   # acqua necessaria (soffione sopra di lui) per lavarlo
SHOWER_TIMEOUT = 60.0  # il soffione non usato sparisce
FAREWELL_SECONDS = 4.0
GUESS_TIMEOUT = 30.0   # "da che parte guardo?": senza clic per tanto, il gioco finisce
GUESS_LOOK = 1.2       # quanto resta girato dalla sua parte
GUESS_REACT = 1.0      # faccia felice o triste dopo ogni turno
LOOK_FRAMES = {"left": 0, "center": 1, "right": 2}   # fotogrammi dell'animazione "look"

# Pallina e raccolta: misure in pixel dello sprite (si moltiplicano per la scala).
GRAVITY = 300.0        # px/s²
BOUNCE = 0.55          # rimbalzo sul terreno
WALL_BOUNCE = 0.7
MAX_THROW = 400.0      # velocità massima di un lancio col mouse
KICK_VX = (60.0, 110.0)
KICK_VY = (160.0, 230.0)
KICK_REACH = 12.0      # distanza a cui ribatte la pallina
KICK_COOLDOWN = 0.6
BALL_SECONDS = 60.0    # durata massima di una partita con la pallina
BALL_IDLE = 12.0       # pallina ferma e nessuno la tocca: fine
CATCH_SECONDS = 30.0
CATCH_SPAWN = (0.5, 1.0)
CATCH_FALL = (45.0, 70.0)
ACORN_CHANCE = 0.25
EVOLVE_SPIN = 2.4      # cerimonia dell'evoluzione: la vecchia forma gira sempre più veloce,
EVOLVE_FLASH = 0.5     # un lampo di luce copre il cambio,
EVOLVE_SHOW = 2.6      # la nuova forma appare felice tra i cuoricini
EVOLVE_FORMS = tuple(f for f in lines_mod.FORMS if f not in lines_mod.EGG_FORMS)
BABY = lines_mod.LINES[lines_mod.DEFAULT_LINE].baby      # se lo stato non dice la forma
EGG = lines_mod.LINES[lines_mod.DEFAULT_LINE].egg
DANCE_HEART = (3.0, 1.0)   # con la musica: un cuoricino ogni 3 s, per 1 s
BAND = 44              # altezza della fascia in cui il mouse lo guida durante la raccolta

# Reazioni agli eventi del motore: animazione, durata (secondi), oggetto mostrato.
# "food" = il cibo dell'evento davanti alla bocca; "medicine" = la boccetta accanto a lui;
# "heart" = cuore sopra la testa.
REACTIONS: dict[str, tuple[str, float, str | None]] = {
    "ate": ("eat", 2.5, "food"),
    "refused": ("sad", 1.5, "food"),
    "bathed": ("bathe", 3.0, None),
    "medicine": ("sick", 1.5, "medicine"),
    "cured": ("happy", 2.0, "heart"),
    "petted": ("happy", 1.5, "heart"),
    "cleaned": ("happy", 1.2, None),
    "angry": ("angry", 2.0, None),
    "evolved": ("happy", 2.5, "heart"),
    "favorite": ("happy", 3.0, "heart"),     # il suo cibo preferito!
    "story": ("happy", 3.0, "book"),          # il libro delle favole davanti a lui
    "planted": ("happy", 1.2, None),
    "watered": ("happy", 1.5, "heart"),
    "harvested": ("happy", 2.5, "heart"),
    "found": ("happy", 2.0, "treasure"),     # il tesoretto trovato, sopra la testa
    "fell_asleep": ("yawn", 1.5, None),      # sbadiglia, poi dorme
    "woke_up": ("stretch", 1.2, None),       # si sveglia e si stiracchia
}
# Se un set di sprite personalizzato non ha un'animazione, si usa questa al suo posto.
ANIM_FALLBACK = {"dance": "happy", "yawn": "sleep", "stretch": "happy", "sit": "idle",
                 "sneeze": "idle", "scratch": "look"}
HEAD_OVERLAYS = ("heart", "zzz")
PLANT_AT = 0.93          # l'orticello: punto fisso della striscia (0 = sinistra, 1 = destra)
WATERING = 2.5           # secondi in cui si vede l'annaffiatoio
BUTTERFLY_FIRST = (90.0, 360.0)      # la prima farfalla arriva dopo un po'...
BUTTERFLY_EVERY = (480.0, 1500.0)    # ...poi una ogni 8-25 minuti
BUTTERFLY_SPEED = 10.0               # pixel dello sprite al secondo
BUTTERFLY_LIFE = 40.0                # se non la prende, se ne va
BUTTERFLY_REACH = 9                  # pixel dello sprite: abbastanza vicino da "prenderla"


@dataclass(frozen=True)
class Sprite:
    """Un elemento da disegnare: fotogramma `frame` di `anim`, in alto a sinistra (x, y)."""
    anim_key: tuple[str, str]   # ("char", forma/anim) oppure ("obj", nome)
    frame: int
    x: int
    y: int
    mirror: bool = False
    angle: int = 0              # rotazione a scatti di 90° (pallina)


@dataclass(frozen=True)
class Hit:
    kind: str          # "spirit", "poop" o "shower"
    ident: int | None
    x: int
    y: int
    w: int
    h: int

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h

    def overlaps(self, other: "Hit") -> bool:
        return (self.x < other.x + other.w and other.x < self.x + self.w
                and self.y < other.y + other.h and other.y < self.y + self.h)


@dataclass(frozen=True)
class Scene:
    sprites: tuple[Sprite, ...] = ()
    hits: tuple[Hit, ...] = ()
    glow: tuple[int, int, int, float] | None = None   # lampo: centro x, y, raggio, opacità

    def hit(self, px: float, py: float) -> Hit | None:
        for h in reversed(self.hits):  # gli ultimi disegnati stanno sopra
            if h.contains(px, py):
                return h
        return None


@dataclass
class _Override:
    anim: str
    until: float
    form: str | None = None
    frame: int | None = None    # fotogramma fisso (per "look")


@dataclass
class GuessGame:
    """Una partita di "da che parte guardo?" sul palco."""
    rounds: int
    until: float                 # scadenza della fase corrente
    played: int = 0
    wins: int = 0
    phase: str = "ask"           # ask (aspetta il clic), wait (risposta), look, react
    looked: str = "center"
    win: bool = False


@dataclass
class _Overlay:
    obj: str            # nome dell'oggetto in sprites.json
    until: float


@dataclass
class Butterfly:
    x: float            # centro, pixel della striscia
    base_y: float       # quota media dell'angolo in alto
    vx: float
    born: float
    leaving: bool = False   # presa (o stanca di aspettare): vola via in alto
    left_at: float = 0.0


@dataclass
class Shower:
    x: float            # angolo in alto a sinistra, pixel della striscia
    y: float
    until: float
    dragging: bool = False
    grab_dx: float = 0.0
    grab_dy: float = 0.0
    wet: float = 0.0    # secondi d'acqua sopra di lui


@dataclass
class Evolution:
    old: str
    new: str
    start: float

    @property
    def total(self) -> float:
        return EVOLVE_SPIN + EVOLVE_FLASH + EVOLVE_SHOW


@dataclass
class Ball:
    x: float                     # centro, pixel della striscia
    y: float
    started: float
    last_touch: float
    vx: float = 0.0
    vy: float = 0.0
    dragging: bool = False
    samples: list = field(default_factory=list)   # (t, x, y) mentre la trascini
    angle: int = 0               # rotazione a scatti di 90°: pixel sempre netti
    roll: float = 0.0
    hits: int = 0
    kick_ready: float = 0.0


@dataclass
class Falling:
    kind: str                    # "leaf" o "acorn"
    x: float
    y: float
    vy: float
    born: float


@dataclass
class CatchGame:
    ends: float
    next_spawn: float
    items: list = field(default_factory=list)
    points: int = 0
    steer_x: float | None = None


@dataclass
class Actor:
    sprites: SpriteSet
    scale: int = 3
    side_margin: int = 24
    walk_speed: float = 14.0          # pixel dello sprite al secondo
    rng: random.Random = field(default_factory=random.Random)

    width: int = 0
    extra_height: int = 0             # finestra più alta della striscia (es. affiancata): spazio sopra
    x: float = 0.0
    facing: int = 1                   # +1 destra, -1 sinistra
    walking: bool = False
    target: float = 0.0
    pause_until: float = 0.0
    status: dict | None = None
    last_event: int | None = None
    override: _Override | None = None
    overlay: _Overlay | None = None
    shower: Shower | None = None
    bathe_requested: bool = False     # il palco lo legge e chiama la doccia vera
    guess: GuessGame | None = None
    guess_rounds: int = 5
    guess_request: str | None = None  # "left"/"right": il palco chiama il motore
    ball: Ball | None = None
    catch: CatchGame | None = None
    acorn_points: int = 3
    tall_height: int = 0              # altezza della striscia durante pallina e raccolta
    play_result: tuple[str, int] | None = None   # (gioco, punteggio) per il motore
    evolution: Evolution | None = None
    hidden_after: float | None = None
    music: bool = False               # un lettore sta suonando: saltella felice
    hidden: bool = False              # finestra a schermo intero sul suo schermo: si nasconde
    # Prima riga non trasparente per (forma, animazione): la calcola il palco dagli sprite.
    head_top: dict = field(default_factory=dict)
    fidget_at: float | None = None    # quando fare il prossimo gesto da fermo
    fidget: str | None = None         # gesto in corso (per i test e il palco)
    butterfly: Butterfly | None = None
    next_butterfly: float | None = None
    # caso a parte per le farfalle: non sposta passeggiate e gesti
    butterfly_rng: random.Random = field(default_factory=random.Random)
    watering_until: float = 0.0
    _anim_name: tuple[str, str] | None = None
    _anim_start: float = 0.0
    _last_tick: float | None = None

    # --- geometria ----------------------------------------------------------

    @property
    def base_height(self) -> int:
        return (self.sprites.frame_size[1] + HEADROOM) * self.scale

    @property
    def tall(self) -> bool:
        return self.ball is not None or self.catch is not None

    @property
    def strip_height(self) -> int:
        """Bassa di solito; durante pallina e raccolta si alza (scelta A)."""
        if self.tall and self.tall_height > self.base_height:
            return self.tall_height
        return self.base_height

    @property
    def line_y(self) -> int:
        """Ordinata della linea su cui poggiano i piedi."""
        fh = self.sprites.frame_size[1]
        return self.strip_height + self.extra_height - (fh - self.sprites.anchor[1]) * self.scale

    def bounds(self) -> tuple[float, float]:
        half = self.sprites.frame_size[0] / 2 * self.scale
        lo = self.side_margin + half
        hi = self.width - self.side_margin - half
        if hi < lo:
            mid = self.width / 2
            return mid, mid
        return lo, hi

    def poop_x(self, frac: float) -> float:
        lo, hi = self.bounds()
        return lo + frac * (hi - lo)

    def resize(self, width: int) -> None:
        first = self.width == 0
        self.width = max(0, int(width))
        lo, hi = self.bounds()
        if first:
            self.x = (lo + hi) / 2
        self.x = min(hi, max(lo, self.x))
        self.target = min(hi, max(lo, self.target))

    def _char_origin(self) -> tuple[int, int]:
        """Angolo in alto a sinistra del fotogramma del personaggio (sulla griglia dei pixel)."""
        s = self.scale
        cx = round(self.x / s) * s
        ax, ay = self.sprites.anchor
        return int(cx - ax * s), int(self.line_y - ay * s)

    def char_hit(self) -> Hit:
        """Zona cliccabile del personaggio: il fotogramma senza i bordi vuoti."""
        s = self.scale
        fw, fh = self.sprites.frame_size
        left, top = self._char_origin()
        pad = max(1, fw // 8) * s
        return Hit("spirit", None, left + pad, top + pad, fw * s - 2 * pad, fh * s - pad)

    # --- stato dal motore ---------------------------------------------------

    def sync(self, status: dict, now: float) -> None:
        """Aggiorna con lo stato del motore e reagisce agli eventi nuovi."""
        events = status.get("events") or []
        newest = max((e["id"] for e in events), default=0)
        if self.last_event is None:      # al primo avvio non si rivivono eventi vecchi
            self.last_event = newest
        elif newest < self.last_event:   # nuovo spiritello: si riparte
            self.last_event = 0
        prev = self.status
        self.status = status
        for e in sorted(events, key=lambda e: e["id"]):
            if e["id"] > self.last_event:
                self._react(e, now, prev)
        self.last_event = max(self.last_event, newest)
        if status.get("phase") == "gone" and self.hidden_after is None:
            self.hidden_after = now  # era già andato: niente da mostrare
        if status.get("phase") not in ("gone", "none"):
            self.hidden_after = None
        if status.get("phase") not in LIVING_PHASES \
                or status.get("asleep") or status.get("sick"):
            self.cancel_shower()
            self.cancel_guess()
            self.cancel_games()

    def _react(self, event: dict, now: float, prev: dict | None) -> None:
        kind = event["type"]
        if kind == "hatched":
            line = lines_mod.LINES.get((self.status or {}).get("line") or "")
            egg = line.egg if line else EGG                 # il guscio della sua linea
            hatch = self.sprites.anim(egg, "hatch")
            self.override = _Override("hatch", now + hatch.duration, form=egg)
        elif kind == "left":
            form = (prev or self.status or {}).get("form") or BABY
            anim = "wave" if event.get("detail") == "farewell" else "sad"
            self.override = _Override(anim, now + FAREWELL_SECONDS, form=form)
            self.hidden_after = now + FAREWELL_SECONDS
            self.cancel_shower()
        elif kind == "egg_laid":
            self.override = None
            self.overlay = None
            self.hidden_after = None
            lo, hi = self.bounds()
            self.x = (lo + hi) / 2
        elif kind == "evolved" and self._start_evolution(event.get("detail") or "", now):
            pass
        elif kind == "shower_offered":
            self._spawn_shower(now)
        elif kind == "game_offered" and event.get("detail") in ("ball", "catch"):
            self.cancel_shower()
            self.cancel_guess()
            self.cancel_games()
            self.override = None
            if event["detail"] == "ball":
                s = self.scale
                lo, hi = self.bounds()
                x = min(hi, max(lo, self.x + 30 * s * self.facing))
                self.ball = Ball(x=x, y=0.0, started=now, last_touch=now)
                # ora la striscia è alta: la pallina parte sopra di lui, dentro la striscia
                self.ball.y = max(self._ball_r(), self.line_y - 70 * s)
            else:
                self.catch = CatchGame(ends=now + CATCH_SECONDS, next_spawn=now + 1.0)
        elif kind == "game_offered" and event.get("detail") == "guess":
            self.cancel_shower()
            self.cancel_games()
            self.override = None
            self.walking = False
            self.facing = 1
            self.guess = GuessGame(self.guess_rounds, now + GUESS_TIMEOUT)
        elif kind == "guessed":
            looked, _, outcome = (event.get("detail") or "").partition("_")
            if looked not in ("left", "right"):
                return
            g = self.guess
            if g is None:            # turno giocato dalla CLI o dall'app: si gira e basta
                self.override = _Override("look", now + GUESS_LOOK, frame=LOOK_FRAMES[looked])
                self.walking = False
                self.pause_until = now + GUESS_LOOK + 1.0
                return
            g.played += 1
            g.win = outcome == "win"
            g.wins += g.win
            g.looked, g.phase, g.until = looked, "look", now + GUESS_LOOK
        elif kind in REACTIONS:
            anim, seconds, overlay = REACTIONS[kind]
            form = (self.status or {}).get("form") or BABY
            if not self.sprites.has(form, anim):
                anim = ANIM_FALLBACK.get(anim, "idle")
            self.override = _Override(anim, now + seconds)
            self.walking = False
            self.pause_until = now + seconds + 1.0
            obj = self._overlay_object(overlay, event.get("detail", ""))
            if obj:
                self.overlay = _Overlay(obj, now + seconds)
            if kind == "bathed":
                self.shower = None
            if kind == "watered":
                self.watering_until = now + WATERING

    def _overlay_object(self, overlay: str | None, detail: str) -> str | None:
        if overlay == "food":
            overlay = f"food_{detail}"
        elif overlay == "treasure":
            overlay = f"treasure_{detail}" if f"treasure_{detail}" in self.sprites.objects \
                else "heart"                  # sprite vecchi: il cuoricino di prima
        if overlay and overlay in self.sprites.objects:
            return overlay
        return None

    # --- soffione della doccia ---------------------------------------------------

    def _shower_size(self) -> tuple[int, int]:
        o = self.sprites.objects.get("shower")
        return (o.width * self.scale, o.height * self.scale) if o else (0, 0)

    def _spawn_shower(self, now: float) -> None:
        if "shower" not in self.sprites.objects or self.width <= 0:
            return
        w, _ = self._shower_size()
        x = self.x + 20 * self.scale          # in alto, un po' di lato: si vede subito
        if x + w > self.width:
            x = self.x - 20 * self.scale - w
        self.shower = Shower(x=max(0.0, min(self.width - w, x)), y=0.0,
                             until=now + SHOWER_TIMEOUT)
        self.walking = False
        self.bathe_requested = False

    def shower_hit(self) -> Hit | None:
        if self.shower is None:
            return None
        w, h = self._shower_size()
        return Hit("shower", None, int(self.shower.x), int(self.shower.y), w, h)

    def begin_shower_drag(self, px: float, py: float) -> bool:
        hit = self.shower_hit()
        if hit is None or not hit.contains(px, py):
            return False
        self.shower.dragging = True
        self.shower.grab_dx, self.shower.grab_dy = px - self.shower.x, py - self.shower.y
        return True

    def drag_shower(self, px: float, py: float) -> None:
        if self.shower is None or not self.shower.dragging:
            return
        w, h = self._shower_size()
        self.shower.x = min(max(0.0, px - self.shower.grab_dx), max(0.0, self.width - w))
        self.shower.y = min(max(0.0, py - self.shower.grab_dy), max(0.0, self.strip_height - h))

    def end_shower_drag(self, now: float) -> None:
        if self.shower is not None:
            self.shower.dragging = False
            self.shower.until = max(self.shower.until, now + 10.0)

    def cancel_shower(self) -> None:
        self.shower = None
        self.bathe_requested = False

    def take_bathe_request(self) -> bool:
        """True una sola volta quando l'acqua è bastata: il palco chiama la doccia vera."""
        if self.bathe_requested:
            self.bathe_requested = False
            return True
        return False

    def shower_over_spirit(self) -> bool:
        hit = self.shower_hit()
        return hit is not None and hit.overlaps(self.char_hit())

    # --- "da che parte guardo?" ---------------------------------------------------

    def guess_click(self, px: float) -> bool:
        """Clic su di lui durante il gioco: sceglie la metà. True se il clic è del gioco."""
        g = self.guess
        if g is None:
            return False
        if g.phase == "ask":
            hit = self.char_hit()
            self.guess_request = "left" if px < hit.x + hit.w / 2 else "right"
            g.phase = "wait"
        return True

    def take_guess_request(self) -> str | None:
        side, self.guess_request = self.guess_request, None
        return side

    def cancel_guess(self) -> None:
        self.guess = None
        self.guess_request = None

    def _tick_guess(self, now: float) -> None:
        g = self.guess
        if g is None or g.phase == "wait" or now < g.until:
            return
        if g.phase == "ask":                      # nessuno ha cliccato: fine
            self.cancel_guess()
        elif g.phase == "look":
            g.phase, g.until = "react", now + GUESS_REACT
        elif g.phase == "react":
            if g.played >= g.rounds:
                good = g.wins * 2 >= g.rounds
                self.cancel_guess()
                self.override = _Override("happy" if good else "sad", now + 2.0)
                if good and "heart" in self.sprites.objects:
                    self.overlay = _Overlay("heart", now + 2.0)
                self.pause_until = now + 3.0
            else:
                g.phase, g.until = "ask", now + GUESS_TIMEOUT

    # --- cerimonia dell'evoluzione ----------------------------------------------------

    def _start_evolution(self, detail: str, now: float) -> bool:
        old, _, new = detail.partition("_")
        if old not in EVOLVE_FORMS or new not in EVOLVE_FORMS or old == new:
            return False                     # es. adulto -> maturo: basta la reazione felice
        self.cancel_shower()
        self.cancel_guess()
        self.cancel_games()
        self.override = None
        self.walking = False
        self.evolution = Evolution(old, new, now)
        self.pause_until = now + self.evolution.total + 1.0
        return True

    def _evo_stage(self, now: float) -> tuple[str, float] | None:
        """("spin" | "flash" | "show", secondi dall'inizio di quella parte)."""
        e = self.evolution
        if e is None:
            return None
        t = now - e.start
        if t < EVOLVE_SPIN:
            return "spin", t
        if t < EVOLVE_SPIN + EVOLVE_FLASH:
            return "flash", t - EVOLVE_SPIN
        return "show", t - EVOLVE_SPIN - EVOLVE_FLASH

    def _tick_evolution(self, now: float) -> None:
        e = self.evolution
        if e is not None and now - e.start >= e.total:
            self.evolution = None
            self.override = _Override("happy", now + 1.0)

    # --- pallina -----------------------------------------------------------------

    def _ball_r(self) -> float:
        o = self.sprites.objects.get("ball")
        return (o.width if o else 12) * self.scale / 2

    def ball_hit(self) -> Hit | None:
        b = self.ball
        if b is None:
            return None
        r = self._ball_r()
        pad = 4 * self.scale                       # un po' più grande: facile da prendere
        return Hit("ball", None, int(b.x - r - pad), int(b.y - r - pad),
                   int(2 * (r + pad)), int(2 * (r + pad)))

    def begin_ball_drag(self, px: float, py: float, now: float) -> bool:
        hit = self.ball_hit()
        if hit is None or not hit.contains(px, py):
            return False
        b = self.ball
        b.dragging, b.vx, b.vy = True, 0.0, 0.0
        b.samples = [(now, px, py)]
        b.last_touch = now
        return True

    def drag_ball(self, px: float, py: float, now: float) -> None:
        b = self.ball
        if b is None or not b.dragging:
            return
        r = self._ball_r()
        b.x = min(max(r, px), max(r, self.width - r))
        b.y = min(max(r, py), self.line_y - r)
        b.samples = [p for p in b.samples if now - p[0] <= 0.1] + [(now, b.x, b.y)]
        b.last_touch = now

    def release_ball(self, now: float) -> None:
        """Lascia la pallina: parte con la velocità del mouse (limitata)."""
        b = self.ball
        if b is None or not b.dragging:
            return
        b.dragging = False
        b.last_touch = now
        pts = [p for p in b.samples if now - p[0] <= 0.1]
        if len(pts) >= 2 and pts[-1][0] > pts[0][0]:
            dt = pts[-1][0] - pts[0][0]
            vx, vy = (pts[-1][1] - pts[0][1]) / dt, (pts[-1][2] - pts[0][2]) / dt
            top = MAX_THROW * self.scale
            speed = math.hypot(vx, vy)
            if speed > top:
                vx, vy = vx * top / speed, vy * top / speed
            b.vx, b.vy = vx, vy
        b.samples = []

    def _tick_ball(self, now: float, dt: float) -> None:
        b = self.ball
        if b is None:
            return
        s = self.scale
        r = self._ball_r()
        floor = self.line_y - r
        if not b.dragging:
            steps = max(1, int(dt / 0.02) + 1)
            h = dt / steps
            for _ in range(steps):
                b.vy += GRAVITY * s * h
                b.x += b.vx * h
                b.y += b.vy * h
                if b.y >= floor:
                    b.y = floor
                    b.vy = -b.vy * BOUNCE if b.vy > 20 * s else 0.0
                    b.vx *= max(0.0, 1 - 2.5 * h)
                if b.y < r:
                    b.y, b.vy = r, abs(b.vy) * 0.5
                if b.x < r or b.x > self.width - r:
                    b.x = min(max(r, b.x), self.width - r)
                    b.vx = -b.vx * WALL_BOUNCE
            if abs(b.vx) < 3 * s and b.y >= floor:
                b.vx = 0.0
            b.roll += abs(b.vx) * dt
            while b.roll >= 3 * s:                    # gira mentre rotola o vola
                b.roll -= 3 * s
                b.angle = (b.angle + (90 if b.vx >= 0 else -90)) % 360
        # lui la rincorre e, quando è vicina e bassa, la ribatte
        lo, hi = self.bounds()
        target = min(hi, max(lo, b.x))
        gap = target - self.x
        step = 2 * self.walk_speed * s * dt
        self.walking = abs(gap) > 6 * s
        if self.walking:
            self.facing = 1 if gap > 0 else -1
            self.x += max(-step, min(step, gap))
        near = abs(b.x - self.x) < KICK_REACH * s and b.y > self.line_y - 26 * s
        if near and not b.dragging and now >= b.kick_ready:
            self.facing = 1 if b.x >= self.x else -1
            if abs(b.x - self.x) < 2 * s:
                self.facing = 1 if self.x < (lo + hi) / 2 else -1   # verso lo spazio libero
            b.vx = self.facing * self.rng.uniform(*KICK_VX) * s
            b.vy = -self.rng.uniform(*KICK_VY) * s
            b.hits += 1
            b.kick_ready = now + KICK_COOLDOWN
            b.last_touch = now
            self.override = _Override("happy", now + 0.35)
        resting = b.vx == 0 and b.vy == 0 and b.y >= floor
        if now - b.started >= BALL_SECONDS or (resting and not b.dragging
                                               and now - b.last_touch >= BALL_IDLE):
            self._end_game("ball", b.hits, now)

    # --- raccolta di foglie e ghiande ------------------------------------------------

    def steer(self, px: float) -> None:
        if self.catch is not None:
            self.catch.steer_x = px

    def band_hit(self) -> Hit | None:
        if self.catch is None:
            return None
        h = BAND * self.scale
        return Hit("band", None, 0, self.line_y - h, self.width, h + 2 * self.scale)

    def _tick_catch(self, now: float, dt: float) -> None:
        c = self.catch
        if c is None:
            return
        s = self.scale
        lo, hi = self.bounds()
        if c.steer_x is not None:
            target = min(hi, max(lo, c.steer_x))
            gap = target - self.x
            step = 3 * self.walk_speed * s * dt
            self.walking = abs(gap) > 2 * s
            if self.walking:
                self.facing = 1 if gap > 0 else -1
                self.x += max(-step, min(step, gap))
        else:
            self.walking = False
        if now >= c.next_spawn and now < c.ends - 2.0:
            kind = "acorn" if self.rng.random() < ACORN_CHANCE else "leaf"
            c.items.append(Falling(kind, self.rng.uniform(lo, hi), -6.0 * s,
                                   self.rng.uniform(*CATCH_FALL) * s, now))
            c.next_spawn = now + self.rng.uniform(*CATCH_SPAWN)
        mouth = self.char_hit()
        kept = []
        for it in c.items:
            it.y += it.vy * dt
            x = self._falling_x(it, now)
            if mouth.contains(x, it.y + 4 * s):
                c.points += self.acorn_points if it.kind == "acorn" else 1
                if "heart" in self.sprites.objects:
                    self.overlay = _Overlay("heart", now + 0.5)
            elif it.y - 6 * s < self.line_y:
                kept.append(it)
        c.items = kept
        if now >= c.ends and not c.items:
            self._end_game("catch", c.points, now)

    def _falling_x(self, it: Falling, now: float) -> float:
        if it.kind == "leaf":                          # le foglie ondeggiano
            return it.x + math.sin((now - it.born) * 3.0) * 4 * self.scale
        return it.x

    def _end_game(self, game: str, score: int, now: float) -> None:
        self.ball = None
        self.catch = None
        self.walking = False
        self.play_result = (game, score)
        good = score > 0
        self.override = _Override("happy" if good else "sad", now + 2.0)
        if good and "heart" in self.sprites.objects:
            self.overlay = _Overlay("heart", now + 2.0)
        self.pause_until = now + 3.0

    def take_play_result(self) -> tuple[str, int] | None:
        res, self.play_result = self.play_result, None
        return res

    def cancel_games(self) -> None:
        """Interrompe pallina e raccolta senza punteggio (si addormenta, si ammala...)."""
        self.ball = None
        self.catch = None

    # --- movimento --------------------------------------------------------

    def base_anim(self) -> str:
        return (self.status or {}).get("animation") or "idle"

    def set_hidden(self, hidden: bool) -> None:
        """Schermo intero: sparisce e lascia perdere doccia e giochi in corso."""
        if hidden and not self.hidden:
            self.cancel_shower()
            self.cancel_guess()
            self.cancel_games()
        self.hidden = hidden

    def dancing(self) -> bool:
        """Con la musica, se è sveglio, sano e non sta facendo altro."""
        st = self.status or {}
        return (self.music and not st.get("asleep") and not st.get("sick")
                and self.can_wander())

    def can_wander(self) -> bool:
        st = self.status or {}
        return (st.get("phase") in LIVING_PHASES
                and self.base_anim() in WANDER_ANIMS and self.override is None
                and self.shower is None and self.guess is None and not self.tall
                and self.evolution is None)

    def tick(self, now: float) -> None:
        dt = 0.0 if self._last_tick is None else min(0.5, max(0.0, now - self._last_tick))
        self._last_tick = now
        if self.override is not None and now >= self.override.until:
            self.override = None
        if self.overlay is not None and now >= self.overlay.until:
            self.overlay = None
        self._tick_shower(now, dt)
        self._tick_guess(now)
        self._tick_evolution(now)
        if self.tall:
            self._tick_ball(now, dt)
            self._tick_catch(now, dt)
            lo, hi = self.bounds()
            self.x = min(hi, max(lo, self.x))
            return
        self._tick_butterfly(now, dt)
        if not self.can_wander():
            self.walking = False
            return
        lo, hi = self.bounds()
        self.fidget = None
        b = self.butterfly
        if b is not None and not b.leaving:     # la rincorre
            self.target = min(hi, max(lo, b.x))
            self.facing = 1 if self.target >= self.x else -1
            self.walking = abs(self.target - self.x) > 1
        if not self.walking:
            if self.dancing():
                return                          # con la musica resta lì a saltellare
            if self.fidget_at is not None and now >= self.fidget_at and not self.hidden:
                self.fidget_at = None
                if self._start_fidget(now):
                    return
            if now >= self.pause_until and hi - lo >= MIN_WALK * self.scale:
                for _ in range(8):
                    t = self.rng.uniform(lo, hi)
                    if abs(t - self.x) >= MIN_WALK * self.scale:
                        break
                self.target = t
                self.walking = True
                self.facing = 1 if self.target > self.x else -1
            return
        speed = self.walk_speed * self.scale
        if (self.status or {}).get("phase") == "mature":
            speed *= 0.6
        step = speed * dt
        if abs(self.target - self.x) <= step:
            self.x = self.target
            self.walking = False
            self.pause_until = now + self.rng.uniform(*PAUSE)
            self.fidget_at = (now + self.rng.uniform(*FIDGET_DELAY)
                              if self.rng.random() < FIDGET_CHANCE else None)
        else:
            self.x += step * self.facing
        self.x = min(hi, max(lo, self.x))

    # --- farfalla ------------------------------------------------------------------

    def _tick_butterfly(self, now: float, dt: float) -> None:
        """Ogni tanto passa una farfalla: lui la rincorre e, se la raggiunge, fa festa."""
        s = self.scale
        if self.next_butterfly is None:
            self.next_butterfly = now + self.butterfly_rng.uniform(*BUTTERFLY_FIRST)
        b = self.butterfly
        if b is None:
            if (now >= self.next_butterfly and self.can_wander() and not self.hidden
                    and not self.dancing() and self.width > 0
                    and "butterfly" in self.sprites.objects):
                lo, hi = self.bounds()
                left = self.x > (lo + hi) / 2           # arriva dal lato lontano da lui
                self.butterfly = Butterfly(
                    x=-6.0 * s if left else self.width + 6.0 * s, base_y=8.0 * s,
                    vx=(1 if left else -1) * BUTTERFLY_SPEED * s, born=now)
                self.next_butterfly = now + self.butterfly_rng.uniform(*BUTTERFLY_EVERY)
            return
        if not b.leaving and (not self.can_wander() or self.hidden
                              or now - b.born > BUTTERFLY_LIFE):
            b.leaving, b.left_at = True, now            # niente festa: vola via e basta
        if not b.leaving and abs(b.x - self.x) <= BUTTERFLY_REACH * s:
            b.leaving, b.left_at = True, now            # presa! un saltello e un cuore
            self.override = _Override("happy", now + 1.6)
            if "heart" in self.sprites.objects:
                self.overlay = _Overlay("heart", now + 1.6)
            self.walking = False
            self.pause_until = now + 2.5
        b.x += b.vx * (2.0 if b.leaving else 1.0) * dt
        if b.leaving and now - b.left_at > 6.0 or b.x < -20 * s or b.x > self.width + 20 * s:
            self.butterfly = None

    def butterfly_pos(self, now: float) -> tuple[int, int] | None:
        """Angolo in alto a sinistra della farfalla, se c'è (a scatti di pixel dello sprite)."""
        b, o = self.butterfly, self.sprites.objects.get("butterfly")
        if b is None or o is None:
            return None
        s = self.scale
        y = b.base_y + math.sin((now - b.born) * 2.4) * 4 * s
        if b.leaving:
            y -= (now - b.left_at) * 14 * s              # sale e sparisce in alto
        x = b.x - o.width * s / 2
        return int(round(x / s) * s), int(round(y / s) * s)

    # --- gesti da fermo -----------------------------------------------------------

    def fidget_weights(self) -> dict[str, float]:
        """Quanto è probabile ogni gesto, secondo come sta e chi è."""
        st = self.status or {}
        needs = st.get("needs") or {}
        form = st.get("form") or BABY
        w = {"look": 3.0, "wave": 1.5, "turn": 2.0, "hop": 0.0, "doze": 0.0, "huff": 0.0,
             "stretch": 1.0, "sit": 1.5, "yawn": 0.0, "sneeze": 0.0, "scratch": 0.0}
        if needs.get("happiness", 0) >= 60:
            w["hop"] = 2.0
        elif needs.get("happiness", 100) < 50:
            w["scratch"] = 1.5
        if needs.get("energy", 100) < 40:
            w["doze"] = 3.0
        if needs.get("energy", 100) < 55:
            w["yawn"] = 2.0
        if needs.get("hygiene", 100) < 40:
            w["sneeze"] = 1.5
        if lines_mod.grade_of(form) == "neglected":   # brontolone: sbuffa e saluta poco
            w["huff"], w["wave"] = 1.5, 0.5
        elif needs.get("hygiene", 100) < 30:
            w["huff"] = 1.0
        if st.get("phase") == "mature":     # da anziano si muove meno: guarda e sonnecchia
            w["hop"] *= 0.5
            w["doze"] += 1.0
            w["sit"] += 1.5
        return {k: v for k, v in w.items()
                if v > 0 and (FIDGETS[k][0] is None or self.sprites.has(form, FIDGETS[k][0]))}

    def _start_fidget(self, now: float) -> bool:
        weights = self.fidget_weights()
        if not weights:
            return False
        name = self.rng.choices(list(weights), weights=list(weights.values()))[0]
        self.fidget = name
        anim, seconds = FIDGETS[name]
        if anim is None:                    # si gira e resta lì ancora un momento
            self.facing = -self.facing
            self.pause_until = max(self.pause_until, now + 1.0)
            return True
        self.override = _Override(anim, now + seconds)
        self.pause_until = max(self.pause_until, now + seconds + self.rng.uniform(0.5, 1.5))
        return True

    def _tick_shower(self, now: float, dt: float) -> None:
        sh = self.shower
        if sh is None:
            return
        if not sh.dragging and now >= sh.until:
            self.cancel_shower()
            return
        if self.bathe_requested:
            return                              # in attesa della risposta del motore
        if self.shower_over_spirit():
            sh.wet += dt
            if sh.wet >= SHOWER_SECONDS:
                self.bathe_requested = True

    # --- scena ------------------------------------------------------------

    def visible(self, now: float) -> bool:
        st = self.status or {}
        if st.get("phase") in (None, "none") or self.hidden or st.get("away"):
            return False                     # in vacanza è dalla baby-sitter del bosco
        if self.hidden_after is not None and now >= self.hidden_after:
            return False
        return True

    def current(self) -> tuple[str, str]:
        """(forma, animazione) da mostrare adesso."""
        st = self.status or {}
        e = self.evolution
        if e is not None and self._last_tick is not None:
            stage, _ = self._evo_stage(self._last_tick)
            if stage == "show":
                return e.new, "happy"
            return e.old, "idle"
        if self.override is not None:
            form = self.override.form or st.get("form") or BABY
            return form, self.override.anim
        g = self.guess
        if g is not None:
            form = st.get("form") or BABY
            if g.phase == "react":
                return form, "happy" if g.win else "sad"
            return form, "look"
        form = st.get("form") or EGG
        if self.tall:                       # durante i giochi: corre o aspetta contento
            anim = "walk" if self.walking else "idle"
            return form, anim
        anim = "walk" if self.walking else self.base_anim()
        if not self.walking and self.dancing():
            anim = "dance"                  # balla a ritmo con le note
        if not self.sprites.has(form, anim):
            anim = ANIM_FALLBACK.get(anim, "idle")
            if not self.sprites.has(form, anim):
                anim = "idle"
        return form, anim

    def _fixed_frame(self) -> int | None:
        if self.override is not None:
            return self.override.frame
        g = self.guess
        if g is not None:
            return LOOK_FRAMES[g.looked if g.phase == "look" else "center"]
        return None

    def scene(self, now: float) -> Scene:
        if not self.visible(now) or self.width <= 0:
            return Scene()
        s = self.scale
        fw, fh = self.sprites.frame_size
        sprites: list[Sprite] = []
        hits: list[Hit] = []

        # Cacche, sotto al personaggio
        st = self.status or {}
        band = self.band_hit()
        if band is not None:                       # raccolta: il mouse qui lo guida
            hits.append(band)
        # L'orticello, in un punto fisso: lui ci passa davanti
        garden = st.get("garden") or {}
        plant = self.sprites.objects.get(f"plant_{garden.get('stage') or 0}")
        if plant is not None and st.get("phase") in LIVING_PHASES:
            px = round((self.poop_x(PLANT_AT) - plant.width * s / 2) / s) * s
            py = self.line_y - (plant.height - 1) * s
            sprites.append(Sprite(("obj", f"plant_{garden['stage']}"), plant.frame_at(now),
                                  int(px), int(py)))
            dry = self.sprites.objects.get("plant_thirsty")
            if garden.get("thirsty") and dry is not None:
                sprites.append(Sprite(("obj", "plant_thirsty"), 0, int(px), int(py)))
            can = self.sprites.objects.get("watering_can")
            if now < self.watering_until and can is not None:
                sprites.append(Sprite(("obj", "watering_can"), can.frame_at(now),
                                      int(px - can.width * s // 2), int(py - can.height * s // 2)))
        poop = self.sprites.objects["poop"]
        for p in st.get("poops") or []:
            px = round(self.poop_x(p["x"]) / s) * s
            left = int(px - poop.width / 2 * s)
            top = self.line_y - poop.height * s
            sprites.append(Sprite(("obj", "poop"), poop.frame_at(now), left, top))
            hits.append(Hit("poop", p["id"], left, top, poop.width * s, poop.height * s))

        form, anim_name = self.current()
        key = (form, anim_name)
        if key != self._anim_name:
            self._anim_name, self._anim_start = key, now
        anim = self.sprites.anim(form, anim_name)
        frame = anim.frame_at(now - self._anim_start)
        fixed = self._fixed_frame()
        if fixed is not None and anim_name == "look":
            frame = min(fixed, anim.frames - 1)
        left, top = self._char_origin()
        mirror = self.facing < 0
        glow = None
        evo = self._evo_stage(now)
        cx, cy = left + fw * s // 2, top + fh * s // 2
        if evo is not None:
            part, t = evo
            if part == "spin":                    # giri sempre più rapidi
                mirror = int(t * t * 3) % 2 == 1
            if part in ("spin", "flash"):         # la luce cresce, esplode, si spegne
                if part == "spin":
                    alpha = max(0.0, (t - EVOLVE_SPIN + 0.8) / 0.8) * 0.6
                else:
                    alpha = 1.0 - abs(t - EVOLVE_FLASH / 2) / (EVOLVE_FLASH / 2) * 0.4
                if alpha > 0:
                    glow = (cx, cy, int(22 * s), min(1.0, alpha))
        sprites.append(Sprite(("char", f"{form}/{anim_name}"), frame, left, top, mirror=mirror))
        hits.append(self.char_hit())
        if evo is not None and evo[0] == "show" and "heart" in self.sprites.objects:
            heart = self.sprites.objects["heart"]
            p = evo[1] / EVOLVE_SHOW
            if p < 0.85:                          # cuoricini che volano via
                for i, ang in enumerate((-150, -115, -90, -65, -30)):
                    rad = math.radians(ang)
                    dist = (18 + 34 * p) * s
                    hx = cx + math.cos(rad) * dist - heart.width * s / 2
                    hy = cy + math.sin(rad) * dist - heart.height * s / 2
                    sprites.append(Sprite(("obj", "heart"), heart.frame_at(now + i * 0.2),
                                          int(round(hx / s) * s), int(max(0, round(hy / s) * s))))

        overlays = []
        if anim_name == "sleep":
            overlays.append("zzz")
        if self.overlay is not None:
            overlays.append(self.overlay.obj)
        elif anim_name in ("happy", "dance") and self.dancing() \
                and now % DANCE_HEART[0] < DANCE_HEART[1]:
            overlays.append("heart")
        for name in overlays:
            o = self.sprites.objects.get(name)
            if o is None:
                continue
            if name in HEAD_OVERLAYS or name.startswith("treasure_"):   # sopra la testa
                head = self.head_top.get((form, anim_name), 0)
                ox = left + (fw * s) // 2 + (2 * s if name == "zzz" else -o.width * s // 2)
                oy = top + (head - o.height + 2) * s
            else:                          # davanti alla bocca, appoggiato a terra
                cx = left + (fw * s) // 2 + self.facing * 11 * s
                ox = cx - o.width * s // 2
                oy = self.line_y - o.height * s - s
            sprites.append(Sprite(("obj", name), o.frame_at(now), int(ox), int(max(0, oy))))

        c = self.catch
        if c is not None:
            for it in c.items:
                o = self.sprites.objects.get(f"{it.kind}_falling")
                if o is None:
                    continue
                x = self._falling_x(it, now)
                swing = it.kind == "leaf" and math.cos((now - it.born) * 3.0) < 0
                sprites.append(Sprite(("obj", f"{it.kind}_falling"), 0,
                                      int(round((x - o.width * s / 2) / s) * s),
                                      int(round((it.y - o.height * s / 2) / s) * s),
                                      mirror=swing))
        ball = self.ball_hit()
        if ball is not None:
            o = self.sprites.objects["ball"]
            b = self.ball
            sprites.append(Sprite(("obj", "ball"), 0,
                                  int(round((b.x - o.width * s / 2) / s) * s),
                                  int(round((b.y - o.height * s / 2) / s) * s), angle=b.angle))
            hits.append(ball)
        fly = self.butterfly_pos(now)
        if fly is not None:
            o = self.sprites.objects["butterfly"]
            sprites.append(Sprite(("obj", "butterfly"), o.frame_at(now), fly[0], max(0, fly[1]),
                                  mirror=self.butterfly.vx < 0))
        shower = self.shower_hit()
        if shower is not None:
            o = self.sprites.objects["shower"]
            sprites.append(Sprite(("obj", "shower"), o.frame_at(now), shower.x, shower.y))
            hits.append(shower)
        return Scene(tuple(sprites), tuple(hits), glow)
