"""Modello dello stato e sua validazione. Il contenuto del file non è mai considerato affidabile."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field

from . import lines as lines_mod

STATE_VERSION = 1

PHASES = ("egg", "baby", "teen", "adult", "mature", "farewell_ready", "gone")
LIVING_PHASES = ("baby", "teen", "adult", "mature")
# Le fasi da cucciolo e da giovane si chiamavano come le forme della linea del muschio.
OLD_PHASES = {"mokko": "baby", "mokkun": "teen"}
FORMS = lines_mod.FORMS          # tutte le forme di tutte le linee (da sprites.json)
ADULT_FORMS = lines_mod.ADULT_FORMS
NEEDS = ("satiety", "happiness", "hygiene", "energy", "health")
CARE_NEEDS = ("satiety", "happiness", "hygiene", "energy")
LEAVE_REASONS = ("farewell", "neglect", "illness")
EVENT_TYPES = (
    "egg_laid", "hatched", "evolved", "poop", "fell_sick", "cured", "fell_asleep", "woke_up", "napped",
    "care_mistake", "farewell_ready", "left", "ate", "refused", "cleaned", "bathed",
    "medicine", "petted", "angry", "light", "shower_offered",
    "game_offered", "played", "guessed", "vacation",
    "favorite", "story", "planted", "watered", "bloomed", "harvested", "found",
    "named",  # solo per leggere stati vecchi: il nome proprio non esiste più
)
MAX_EVENTS = 50
MAX_POOPS = 50
MAX_PET_CLICKS = 100
MAX_DETAIL = 32
MIN_TS = 946_684_800.0     # 2000-01-01
MAX_TS = 7_258_118_400.0   # 2200-01-01
MAX_WEIGHT = 10_000.0
MAX_COUNTER = 2**53

_SPIRIT_ID = re.compile(r"^[0-9a-f]{16,64}$")
_DETAIL = re.compile(r"^[a-z0-9_]{0,32}$")


@dataclass
class State:
    spirit_id: str
    rng_seed: str
    phase: str
    form: str
    born_at: float
    phase_started_at: float
    last_tick: float
    version: int = STATE_VERSION
    line: str = lines_mod.DEFAULT_LINE   # linea evolutiva (sezione "lines" di sprites.json)
    rng_counter: int = 0
    needs: dict[str, float] = field(default_factory=lambda: {k: 100.0 for k in NEEDS})
    weight: float = 0.0
    sick_since: float | None = None
    sick_counted: bool = False
    light_on: bool = True
    asleep: bool = False
    poops: list[dict] = field(default_factory=list)
    poop_seq: int = 0
    next_poop_at: float | None = None
    nap_until: float | None = None    # pisolino in corso: dorme fino a quest'ora
    away_since: float | None = None   # in vacanza (dalla baby-sitter del bosco) da quest'ora
    favorite_known: bool = False      # hai scoperto il suo cibo preferito
    last_story_at: float | None = None
    plant_stage: int = 0              # 0 niente, 1 seme, 2 germoglio, 3 bocciolo, 4 fiore
    plant_growth: float = 0.0         # ore di crescita (solo quando è annaffiato)
    watered_until: float | None = None
    found: list[str] = field(default_factory=list)   # tesoretti da mettere nella collezione
    care_mistakes: int = 0
    crit_minutes: dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in CARE_NEEDS})
    crit_counted: dict[str, bool] = field(default_factory=lambda: {k: False for k in CARE_NEEDS})
    critical_since: float | None = None
    pet_clicks: list[float] = field(default_factory=list)
    last_pet_at: float | None = None
    play_window_start: float | None = None   # finestra di un'ora per il limite dei giochi
    play_window_gain: float = 0.0
    left_at: float | None = None
    leave_reason: str | None = None
    final_phase: str | None = None
    album_recorded: bool = False
    events: list[dict] = field(default_factory=list)
    event_seq: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


class InvalidState(ValueError):
    """Il contenuto non è uno stato valido; il messaggio indica il campo."""


# --- validatori elementari -------------------------------------------------

def _num(raw: dict, key: str, lo: float, hi: float) -> float:
    val = raw.get(key)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise InvalidState(key)
    val = float(val)
    if not math.isfinite(val) or not lo <= val <= hi:
        raise InvalidState(key)
    return val


def _opt_num(raw: dict, key: str, lo: float, hi: float) -> float | None:
    if raw.get(key) is None:
        return None
    return _num(raw, key, lo, hi)


def _int(raw: dict, key: str, lo: int, hi: int) -> int:
    val = raw.get(key)
    if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
        raise InvalidState(key)
    return val


def _bool(raw: dict, key: str) -> bool:
    val = raw.get(key)
    if not isinstance(val, bool):
        raise InvalidState(key)
    return val


def _choice(raw: dict, key: str, options: tuple[str, ...], optional: bool = False) -> str | None:
    val = raw.get(key)
    if val is None and optional:
        return None
    if not isinstance(val, str) or val not in options:
        raise InvalidState(key)
    return val


def old_phase(val: object) -> object:
    """Nome di fase di un file vecchio -> nome attuale (il resto passa com'è)."""
    return OLD_PHASES.get(val, val) if isinstance(val, str) else val


def _ts(raw: dict, key: str) -> float:
    return _num(raw, key, MIN_TS, MAX_TS)


def _opt_ts(raw: dict, key: str) -> float | None:
    return _opt_num(raw, key, MIN_TS, MAX_TS)


MAX_FOUND = 5
TREASURE_KINDS = ("pebble", "feather", "flower", "pinecone", "clover", "crystal")


def _found(val: object) -> list[str]:
    if not isinstance(val, list) or len(val) > MAX_FOUND \
            or any(not isinstance(v, str) or v not in TREASURE_KINDS for v in val):
        raise InvalidState("found")
    return list(val)


def from_dict(raw: object) -> State:
    """Costruisce uno State da dati non fidati. Solleva InvalidState col nome del campo."""
    if not isinstance(raw, dict):
        raise InvalidState("root")
    if raw.get("version") != STATE_VERSION or isinstance(raw.get("version"), bool):
        raise InvalidState("version")

    spirit_id = raw.get("spirit_id")
    if not isinstance(spirit_id, str) or not _SPIRIT_ID.match(spirit_id):
        raise InvalidState("spirit_id")
    rng_seed = raw.get("rng_seed")
    if not isinstance(rng_seed, str) or not _SPIRIT_ID.match(rng_seed):
        raise InvalidState("rng_seed")

    phase = _choice({"phase": old_phase(raw.get("phase"))}, "phase", PHASES)
    form = _choice(raw, "form", FORMS)
    line = raw.get("line", lines_mod.line_of(form))       # stati vecchi: dalla forma
    if not isinstance(line, str) or line not in lines_mod.LINES:
        raise InvalidState("line")
    born_at = _ts(raw, "born_at")
    phase_started_at = _ts(raw, "phase_started_at")
    last_tick = _ts(raw, "last_tick")
    if not born_at <= phase_started_at <= last_tick:
        raise InvalidState("phase_started_at")

    needs_raw = raw.get("needs")
    if not isinstance(needs_raw, dict) or set(needs_raw) != set(NEEDS):
        raise InvalidState("needs")
    needs = {k: _num(needs_raw, k, 0, 100) for k in NEEDS}

    poops_raw = raw.get("poops")
    if not isinstance(poops_raw, list) or len(poops_raw) > MAX_POOPS:
        raise InvalidState("poops")
    poops, seen = [], set()
    poop_seq = _int(raw, "poop_seq", 0, MAX_COUNTER)
    for item in poops_raw:
        if not isinstance(item, dict):
            raise InvalidState("poops")
        pid = _int(item, "id", 1, poop_seq)
        if pid in seen:
            raise InvalidState("poops")
        seen.add(pid)
        at = _ts(item, "at")
        if at > last_tick:
            raise InvalidState("poops")
        poops.append({"id": pid, "x": _num(item, "x", 0, 1), "at": at,
                      "awake_minutes": _num(item, "awake_minutes", 0, 1e9),
                      "counted": _bool(item, "counted")})

    crit_minutes_raw = raw.get("crit_minutes")
    crit_counted_raw = raw.get("crit_counted")
    if (not isinstance(crit_minutes_raw, dict) or set(crit_minutes_raw) != set(CARE_NEEDS)
            or not isinstance(crit_counted_raw, dict) or set(crit_counted_raw) != set(CARE_NEEDS)):
        raise InvalidState("crit_minutes")
    crit_minutes = {k: _num(crit_minutes_raw, k, 0, 1e9) for k in CARE_NEEDS}
    crit_counted = {k: _bool(crit_counted_raw, k) for k in CARE_NEEDS}

    clicks_raw = raw.get("pet_clicks")
    if not isinstance(clicks_raw, list) or len(clicks_raw) > MAX_PET_CLICKS:
        raise InvalidState("pet_clicks")
    pet_clicks = [_ts({"t": c}, "t") for c in clicks_raw]

    event_seq = _int(raw, "event_seq", 0, MAX_COUNTER)
    events_raw = raw.get("events")
    if not isinstance(events_raw, list) or len(events_raw) > MAX_EVENTS:
        raise InvalidState("events")
    events, last_id = [], 0
    for ev in events_raw:
        if not isinstance(ev, dict):
            raise InvalidState("events")
        eid = _int(ev, "id", 1, event_seq)
        if eid <= last_id:
            raise InvalidState("events")
        last_id = eid
        detail = ev.get("detail", "")
        if not isinstance(detail, str) or not _DETAIL.match(detail):
            raise InvalidState("events")
        events.append({"id": eid, "type": _choice(ev, "type", EVENT_TYPES), "at": _ts(ev, "at"),
                       "detail": detail})

    state = State(
        spirit_id=spirit_id, rng_seed=rng_seed, phase=phase, form=form, line=line,
        born_at=born_at,
        phase_started_at=phase_started_at, last_tick=last_tick,
        rng_counter=_int(raw, "rng_counter", 0, MAX_COUNTER),
        needs=needs,
        weight=_num(raw, "weight", 0, MAX_WEIGHT),
        sick_since=_opt_ts(raw, "sick_since"),
        sick_counted=_bool(raw, "sick_counted"),
        light_on=_bool(raw, "light_on"),
        asleep=_bool(raw, "asleep"),
        poops=poops, poop_seq=poop_seq,
        next_poop_at=_opt_ts(raw, "next_poop_at"),
        nap_until=_opt_ts(raw, "nap_until"),
        away_since=_opt_ts(raw, "away_since"),   # stati vecchi: assente = None
        # orto, storie e tesoretti: negli stati vecchi mancano, si parte da zero
        favorite_known=_bool(raw, "favorite_known") if "favorite_known" in raw else False,
        last_story_at=_opt_ts(raw, "last_story_at"),
        plant_stage=_int(raw, "plant_stage", 0, 4) if "plant_stage" in raw else 0,
        plant_growth=_num(raw, "plant_growth", 0, 1e7) if "plant_growth" in raw else 0.0,
        watered_until=_opt_ts(raw, "watered_until"),
        found=_found(raw.get("found", [])),
        care_mistakes=_int(raw, "care_mistakes", 0, MAX_COUNTER),
        crit_minutes=crit_minutes, crit_counted=crit_counted,
        critical_since=_opt_ts(raw, "critical_since"),
        pet_clicks=pet_clicks,
        last_pet_at=_opt_ts(raw, "last_pet_at"),
        play_window_start=_opt_ts(raw, "play_window_start"),
        play_window_gain=_opt_num(raw, "play_window_gain", 0, 100) or 0.0,  # stati vecchi: 0
        left_at=_opt_ts(raw, "left_at"),
        leave_reason=_choice(raw, "leave_reason", LEAVE_REASONS, optional=True),
        final_phase=_choice({"final_phase": old_phase(raw.get("final_phase"))},
                            "final_phase", PHASES, optional=True),
        album_recorded=_bool(raw, "album_recorded"),
        events=events, event_seq=event_seq,
    )
    _check_consistency(state)
    return state


def _check_consistency(s: State) -> None:
    """Regole tra campi: una fase e una forma che non stanno insieme sono manomissione."""
    line = lines_mod.LINES[s.line]
    adults = tuple(line.adult.values())
    allowed_forms = {
        "egg": (line.egg,), "baby": (line.baby,), "teen": (line.teen,),
        "adult": adults, "mature": adults, "farewell_ready": adults,
        "gone": line.forms,
    }
    if s.form not in allowed_forms[s.phase]:
        raise InvalidState("form")
    for key in ("sick_since", "critical_since", "last_pet_at", "play_window_start",
                "last_story_at"):
        val = getattr(s, key)
        if val is not None and val > s.last_tick + 3600:
            raise InvalidState(key)
    if s.phase == "gone":
        if s.left_at is None or s.leave_reason is None or s.final_phase is None:
            raise InvalidState("left_at")
        if s.final_phase == "gone" or not s.born_at <= s.left_at <= s.last_tick:
            raise InvalidState("final_phase")
    elif s.left_at is not None or s.leave_reason is not None or s.album_recorded:
        raise InvalidState("left_at")
    # come per gli altri orari: al massimo un po' oltre l'ultimo passo simulato
    if s.away_since is not None and (s.phase not in LIVING_PHASES
                                     or s.away_since > s.last_tick + 3600
                                     or s.nap_until is not None):
        raise InvalidState("away_since")
    if s.nap_until is not None and (not s.asleep or s.nap_until > s.last_tick + 240 * 60):
        raise InvalidState("nap_until")
