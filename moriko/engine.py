"""Regole di Moriko: simulazione nel tempo reale e azioni di cura. Nessun I/O qui."""

from __future__ import annotations

import hashlib
import math
import random
import secrets

from . import lines as lines_mod
from .clock import Clock
from .config import FOODS, GAMES, PACES, SIDES, TREASURES, hhmm_minutes
from .errors import MorikoError
from .lines import GRADES, LINES
from .seasons import season_at
from .state import (CARE_NEEDS, LIVING_PHASES, MAX_EVENTS, MAX_FOUND, MAX_PET_CLICKS, NEEDS,
                    State)

HOUR = 3600.0
DAY = 86400.0
NEXT_PHASE = {"egg": "baby", "baby": "teen", "teen": "adult", "adult": "mature",
              "mature": "farewell_ready"}
COUNTS_CARE = ("baby", "teen")


def shift_times(s: State, d: float) -> None:
    """Sposta avanti di d secondi tutti gli orari dello spiritello, tranne la storia degli
    eventi e l'inizio della vacanza: per lui è come se quel tempo non fosse passato."""
    if d <= 0:
        return
    s.born_at += d
    s.phase_started_at += d
    s.last_tick += d
    for key in ("sick_since", "next_poop_at", "nap_until", "critical_since", "last_pet_at",
                "play_window_start", "last_story_at", "watered_until"):
        if getattr(s, key) is not None:
            setattr(s, key, getattr(s, key) + d)
    for p in s.poops:
        p["at"] += d
    s.pet_clicks = [c + d for c in s.pet_clicks]


class Engine:
    def __init__(self, cfg: dict, clock: Clock) -> None:
        self.cfg = cfg
        self.clock = clock
        self._sleep_start = hhmm_minutes(cfg["sleep"]["start"])
        self._sleep_end = hhmm_minutes(cfg["sleep"]["end"])
        self._dusk = hhmm_minutes(cfg["sleep"]["dusk"])

    # --- tempo ------------------------------------------------------------

    def phase_duration(self, phase: str) -> float | None:
        t = self.cfg["time"]
        return {
            "egg": t["egg_minutes"] * 60,
            "baby": t["baby_days"] * DAY,
            "teen": t["teen_days"] * DAY,
            "adult": t["adult_days"] * DAY,
            "mature": t["mature_days"] * DAY,
        }.get(phase)

    def season(self) -> dict:
        """Stagione del calendario del bosco (inventato) e giorni che mancano al cambio."""
        name, left = season_at(self.clock.local(self.clock.now()).date(),
                               self.cfg["seasons"]["days"])
        return {"name": name, "days_left": left}

    def is_night(self, ts: float) -> bool:
        lt = self.clock.local(ts)
        minute = lt.hour * 60 + lt.minute
        start, end = self._sleep_start, self._sleep_end
        if start < end:
            return start <= minute < end
        return minute >= start or minute < end

    def is_dusk(self, ts: float) -> bool:
        """Sera: dal crepuscolo all'ora del sonno (gli spiriti con l'animazione glow brillano)."""
        lt = self.clock.local(ts)
        minute = lt.hour * 60 + lt.minute
        start, end = self._dusk, self._sleep_start
        if start <= end:
            return start <= minute < end
        return minute >= start or minute < end

    def effective_now(self, s: State | None) -> float:
        """L'ora usata per le azioni: mai prima dell'ultimo passo simulato."""
        now = self.clock.now()
        return now if s is None else max(now, s.last_tick)

    # --- creazione ----------------------------------------------------------

    def new_egg(self, line: str | None = None) -> State:
        """Un uovo nuovo. La linea (muschio, ruscello, roccia…) è estratta a caso tra quelle
        di sprites.json, con il seme dello spiritello: la si scopre guardando l'uovo."""
        now = self.clock.now()
        seed = secrets.token_hex(8)
        if line is None:
            line = random.Random(f"{seed}:line").choice(list(LINES))
        s = State(spirit_id=secrets.token_hex(8), rng_seed=seed, phase="egg",
                  line=line, form=LINES[line].egg, born_at=now, phase_started_at=now,
                  last_tick=now)
        self._event(s, "egg_laid", now)
        return s

    # --- simulazione --------------------------------------------------------

    def advance(self, s: State) -> bool:
        """Porta lo stato fino a adesso, un passo alla volta. Restituisce True se è cambiato.

        Se l'orologio è tornato indietro il tempo resta fermo (niente ringiovanimento).
        """
        now = self.clock.now()
        tick = float(self.cfg["time"]["tick_seconds"])
        if now < s.last_tick + tick:
            return False
        if s.away_since is not None:
            # In vacanza il suo tempo è fermo: tutto slitta in avanti insieme all'orologio.
            shift_times(s, now - s.last_tick)
            return True
        steps = int((now - s.last_tick) // tick)
        t = s.last_tick
        dt_h = tick / HOUR
        for _ in range(steps):
            t += tick
            if s.phase in ("gone", "farewell_ready"):
                # Fasi ferme: nessun bisogno da simulare, si salta direttamente ad adesso.
                t = s.last_tick + steps * tick
                if s.phase == "farewell_ready":
                    self._update_sleep(s, t)
                break
            self._step(s, t, dt_h)
        s.last_tick = t
        return True

    def _step(self, s: State, t: float, dt_h: float) -> None:
        if s.phase == "egg":
            if t >= s.phase_started_at + self.phase_duration("egg"):
                self._next_phase(s, t)
            return

        cfg = self.cfg
        needs = s.needs
        n, sl, hc = cfg["needs"], cfg["sleep"], cfg["health"]
        self._update_sleep(s, t)
        asleep = s.asleep

        # Bisogni (il ritmo scelto nelle impostazioni accelera o rallenta i cali)
        pace = PACES[cfg["pace"]]
        needs["satiety"] -= n["satiety"] * (sl["satiety_factor"] if asleep else 1) * pace * dt_h
        needs["happiness"] -= (n["happiness"] * (sl["happiness_factor"] if asleep else 1)
                               * pace * dt_h)
        hygiene_rate = n["hygiene"] * (sl["hygiene_factor"] if asleep else 1)
        needs["hygiene"] -= (hygiene_rate + n["hygiene_per_poop"] * len(s.poops)) * pace * dt_h
        if asleep and s.nap_until is not None:   # pisolino: recupero fisso, luce o no
            nap = cfg["nap"]
            gain = nap["energy"] / (nap["minutes"] / 60)
            needs["energy"] += gain * dt_h
        elif asleep:
            gain = sl["energy_gain_light_on"] if s.light_on else sl["energy_gain"]
            needs["energy"] += gain * dt_h
        else:
            needs["energy"] -= n["energy"] * pace * dt_h

        # Peso: da sveglio consuma, mai sotto la base della fase
        base = self._weight_base(s.phase)
        if not asleep and s.weight > base:
            s.weight = max(base, s.weight - cfg["weight"]["burn_per_day"] * dt_h / 24)

        # Cacche: arrivano dopo i pasti, mai mentre dorme
        if not asleep and s.next_poop_at is not None and t >= s.next_poop_at:
            s.next_poop_at = None
            if len(s.poops) < cfg["poop"]["max"]:
                s.poop_seq += 1
                x = round(self._rand(s).uniform(0.1, 0.9), 4)
                s.poops.append({"id": s.poop_seq, "x": x, "at": t, "awake_minutes": 0.0,
                                "counted": False})
                self._event(s, "poop", t, str(s.poop_seq))

        # Salute
        bad = (any(needs[k] < n["low"] for k in CARE_NEEDS)
               or len(s.poops) >= hc["poops_bad"])
        sick = s.sick_since is not None
        if bad:
            needs["health"] -= hc["loss"] * dt_h
        if sick:
            needs["health"] -= hc["sick_loss"] * dt_h
        if s.weight > base + cfg["weight"]["overweight_margin"]:
            needs["health"] -= hc["overweight_loss"] * dt_h
        elif not bad and not sick:
            needs["health"] += hc["recover"] * dt_h
        for k in NEEDS:
            needs[k] = min(100.0, max(0.0, needs[k]))

        if not sick and needs["health"] < hc["sick_below"]:
            s.sick_since = t
            s.sick_counted = False
            self._event(s, "fell_sick", t)

        self._grow_plant(s, t, dt_h)
        self._find_treasure(s, t, dt_h, asleep)

        self._care_mistakes(s, t, dt_h)
        if self._check_leave(s, t):
            return

        duration = self.phase_duration(s.phase)
        if duration is not None and t >= s.phase_started_at + duration:
            self._next_phase(s, t)

    def _grow_plant(self, s: State, t: float, dt_h: float) -> None:
        """L'orticello cresce solo nelle ore in cui ha acqua; se ha sete aspetta, non muore."""
        if not 1 <= s.plant_stage <= 3 or s.watered_until is None or t > s.watered_until:
            return
        s.plant_growth += dt_h
        per_stage = self.cfg["garden"]["grow_days"] * 24 / 3
        stage = min(4, 1 + int(round(s.plant_growth, 6) / per_stage))   # niente errori di somma
        if stage > s.plant_stage:
            s.plant_stage = stage
            if stage == 4:
                self._event(s, "bloomed", t)

    def _find_treasure(self, s: State, t: float, dt_h: float, asleep: bool) -> None:
        """Da sveglio e in salute ogni tanto trova un tesoretto. Il caso dipende solo dal
        seme e dall'ora: non sposta gli altri tiri (cacche, evoluzione)."""
        if asleep or s.sick_since is not None or len(s.found) >= MAX_FOUND:
            return
        chance = self.cfg["treasures"]["per_day"] / 16 * dt_h     # ~16 ore sveglio al giorno
        rng = random.Random(f"{s.rng_seed}:treasure:{int(t)}")
        if rng.random() >= chance:
            return
        kinds = list(TREASURES)
        kind = rng.choices(kinds, weights=[TREASURES[k] for k in kinds])[0]
        s.found.append(kind)
        self._event(s, "found", t, kind)

    def _update_sleep(self, s: State, t: float) -> None:
        if s.nap_until is not None:
            if t < s.nap_until:
                return                      # pisolino in corso: dorme comunque
            s.nap_until = None              # finito: se è già notte continua a dormire
        night = self.is_night(t)
        if night != s.asleep:
            s.asleep = night
            if night:
                self._event(s, "fell_asleep", t)
            else:
                s.light_on = True  # al mattino la luce si riaccende da sola
                self._event(s, "woke_up", t)

    def _care_mistakes(self, s: State, t: float, dt_h: float) -> None:
        care = self.cfg["care"]
        counts = s.phase in COUNTS_CARE

        def mistake(detail: str) -> None:
            if counts:
                s.care_mistakes += 1
                self._event(s, "care_mistake", t, detail)

        for k in CARE_NEEDS:
            if s.needs[k] <= self.cfg["needs"]["critical"]:
                if not s.asleep:
                    s.crit_minutes[k] += dt_h * 60
                if not s.crit_counted[k] and s.crit_minutes[k] >= care["critical_minutes"]:
                    s.crit_counted[k] = True
                    mistake(k)
            else:
                s.crit_minutes[k] = 0.0
                s.crit_counted[k] = False
        for p in s.poops:
            if not s.asleep:
                p["awake_minutes"] += dt_h * 60
            if not p["counted"] and p["awake_minutes"] >= care["poop_minutes"]:
                p["counted"] = True
                mistake("poop")
        if (s.sick_since is not None and not s.sick_counted
                and t - s.sick_since >= care["sick_minutes"] * 60):
            s.sick_counted = True
            mistake("sick")

    def _check_leave(self, s: State, t: float) -> bool:
        lv = self.cfg["leave"]
        if s.sick_since is not None and t - s.sick_since >= lv["sick_hours"] * HOUR:
            self._leave(s, t, "illness")
            return True
        if s.needs["satiety"] <= 0 or s.needs["health"] <= 0:
            if s.critical_since is None:
                s.critical_since = t
            elif t - s.critical_since >= lv["critical_hours"] * HOUR:
                self._leave(s, t, "neglect")
                return True
        else:
            s.critical_since = None
        return False

    def _leave(self, s: State, t: float, reason: str) -> None:
        s.final_phase = s.phase
        s.phase = "gone"
        s.left_at = t
        s.leave_reason = reason
        s.asleep = False
        s.nap_until = None
        s.next_poop_at = None
        self._event(s, "left", t, reason)

    def _next_phase(self, s: State, t: float) -> None:
        nxt = NEXT_PHASE[s.phase]
        prev = s.phase
        s.phase = nxt
        s.phase_started_at = t
        line = LINES[s.line]
        if prev == "egg":
            s.form = line.baby
            s.needs = {"satiety": 80.0, "happiness": 80.0, "hygiene": 100.0, "energy": 100.0,
                       "health": 100.0}
            s.weight = float(self._weight_base("baby"))
            s.asleep = self.is_night(t)
            self._event(s, "hatched", t)
            return
        old_form = s.form
        if nxt == "teen":
            s.form = line.teen
        elif nxt == "adult":
            s.form = line.adult[self.adult_grade(s.care_mistakes, self._rand(s))]
        if nxt == "farewell_ready":
            # Fine vita: smette di avere bisogni e aspetta il saluto, sereno.
            s.sick_since = None
            s.sick_counted = False
            s.critical_since = None
            s.next_poop_at = None
            self._event(s, "farewell_ready", t)
            return
        s.weight = max(s.weight, float(self._weight_base(nxt)))
        if s.form != old_form:
            self._event(s, "evolved", t, f"{old_form}_{s.form}")   # es. mokkun_hotaruppi
        else:
            self._event(s, "evolved", t, nxt)                      # adulto -> maturo

    def care_level(self, mistakes: int) -> str:
        care = self.cfg["care"]
        if mistakes <= care["great_max"]:
            return "great"
        if mistakes <= care["good_max"]:
            return "good"
        return "poor"

    def adult_grade(self, mistakes: int, rng: random.Random) -> str:
        """Quale dei tre adulti della linea: estratto a sorte, con probabilità che dipendono
        dalle cure (come un Tamagotchi). 'great', 'normal' o 'neglected'."""
        weights = self.cfg["evolution"][self.care_level(mistakes)]
        grades = [g for g in GRADES if weights.get(g, 0) > 0]
        return rng.choices(grades, weights=[weights[g] for g in grades])[0]

    def _weight_base(self, phase: str) -> float:
        return float(self.cfg["weight"].get(phase, self.cfg["weight"]["mature"])) \
            if phase in LIVING_PHASES else 0.0

    # --- casualità con seme e eventi ------------------------------------------

    def _rand(self, s: State) -> random.Random:
        s.rng_counter += 1
        return random.Random(f"{s.rng_seed}:{s.rng_counter}")

    def _event(self, s: State, kind: str, at: float, detail: str = "") -> None:
        s.event_seq += 1
        s.events.append({"id": s.event_seq, "type": kind, "at": at, "detail": detail})
        if len(s.events) > MAX_EVENTS:
            del s.events[: len(s.events) - MAX_EVENTS]

    # --- azioni -----------------------------------------------------------

    def _require_awake_spirit(self, s: State | None, *, allow_asleep: bool = False) -> float:
        if s is None:
            raise MorikoError("no_spirit")
        if s.phase == "gone":
            raise MorikoError("gone")
        if s.phase == "egg":
            raise MorikoError("is_egg")
        if s.phase == "farewell_ready":
            raise MorikoError("waiting_goodbye")
        if s.away_since is not None:
            raise MorikoError("away")
        if s.asleep and not allow_asleep:
            if s.nap_until is not None:
                raise MorikoError("napping", minutes=self.nap_minutes_left(s))
            raise MorikoError("asleep", wake=self.cfg["sleep"]["end"])
        return self.effective_now(s)

    def feed(self, s: State | None, food: str) -> None:
        if food not in FOODS:
            raise MorikoError("usage")
        now = self._require_awake_spirit(s)
        if s.needs["satiety"] >= self.cfg["feeding"]["full"]:
            self._event(s, "refused", now, food)
            raise MorikoError("full")
        f = self.cfg["food"][food]
        s.needs["satiety"] = min(100.0, s.needs["satiety"] + f["satiety"])
        s.needs["happiness"] = min(100.0, s.needs["happiness"] + f["happiness"])
        s.needs["health"] = min(100.0, s.needs["health"] + f["health"])
        s.weight = min(10_000.0, s.weight + f["weight"])
        if food == self.favorite_food(s):
            s.needs["happiness"] = min(100.0, s.needs["happiness"]
                                       + self.cfg["favorite"]["happiness"])
            s.favorite_known = True
            self._event(s, "favorite", now, food)
        if s.next_poop_at is None:
            p = self.cfg["poop"]
            hours = self._rand(s).uniform(p["min_hours_after_meal"], p["max_hours_after_meal"])
            s.next_poop_at = now + hours * HOUR
        self._event(s, "ate", now, food)

    def clean(self, s: State | None, poop_id: int | None = None) -> int:
        """Toglie una cacca (o tutte). Si può fare anche mentre dorme."""
        now = self._require_awake_spirit(s, allow_asleep=True)
        if not s.poops:
            raise MorikoError("nothing_to_clean")
        if poop_id is None:
            removed = len(s.poops)
            s.poops.clear()
        else:
            before = len(s.poops)
            s.poops = [p for p in s.poops if p["id"] != poop_id]
            removed = before - len(s.poops)
            if not removed:
                raise MorikoError("no_such_poop", id=poop_id)
        self._event(s, "cleaned", now, "all" if poop_id is None else str(poop_id))
        return removed

    def bathe(self, s: State | None) -> None:
        now = self._require_awake_spirit(s)
        s.needs["hygiene"] = max(s.needs["hygiene"], float(self.cfg["bath"]["hygiene"]))
        self._event(s, "bathed", now)

    def offer_shower(self, s: State | None) -> None:
        """Il palco mostra il soffione: la doccia avviene quando lo trascini sopra di lui."""
        now = self._require_awake_spirit(s)
        self._event(s, "shower_offered", now)

    def medicine(self, s: State | None) -> bool:
        """Dà una medicina. Restituisce True se è guarito."""
        now = self._require_awake_spirit(s, allow_asleep=True)
        if s.sick_since is None:
            raise MorikoError("not_sick")
        hc = self.cfg["health"]
        s.needs["health"] = min(100.0, s.needs["health"] + hc["medicine_dose"])
        self._event(s, "medicine", now)
        if s.needs["health"] >= hc["sick_below"]:
            s.sick_since = None
            s.sick_counted = False
            self._event(s, "cured", now)
            return True
        return False

    def pet(self, s: State | None, click: bool = False) -> str:
        """Carezza (mouse che passa sopra) o clic. Restituisce 'happy', 'calm' o 'angry'.

        Solo i clic contano per il fastidio: troppi in poco tempo e si arrabbia.
        """
        now = self._require_awake_spirit(s)
        pc = self.cfg["pet"]
        if click:
            window = pc["spam_window_seconds"]
            s.pet_clicks = [c for c in s.pet_clicks
                            if now - window < c <= now][-MAX_PET_CLICKS + 1:]
            s.pet_clicks.append(now)
            if len(s.pet_clicks) >= pc["spam_clicks"]:
                s.pet_clicks.clear()
                s.needs["happiness"] = max(0.0, s.needs["happiness"] - pc["angry_happiness"])
                self._event(s, "angry", now)
                return "angry"
        if s.last_pet_at is not None and 0 <= now - s.last_pet_at < pc["cooldown_seconds"]:
            return "calm"
        s.last_pet_at = now
        s.needs["happiness"] = min(100.0, s.needs["happiness"] + pc["happiness"])
        self._event(s, "petted", now)
        return "happy"

    # --- giochi ---------------------------------------------------------------

    def _require_playful(self, s: State | None) -> float:
        now = self._require_awake_spirit(s)
        if s.sick_since is not None:
            raise MorikoError("too_sick")
        if s.needs["energy"] < self.cfg["play"]["min_energy"]:
            raise MorikoError("too_tired")
        return now

    def _play_gain(self, s: State, now: float, gain: float) -> float:
        """Felicità dai giochi, entro il limite orario (che si azzera dopo un'ora)."""
        start = s.play_window_start
        if start is None or not 0 <= now - start < HOUR:
            s.play_window_start, s.play_window_gain = now, 0.0
        cap = self.cfg["play"]["max_happiness_per_hour"]
        gain = max(0.0, min(gain, cap - s.play_window_gain))
        s.play_window_gain += gain
        s.needs["happiness"] = min(100.0, s.needs["happiness"] + gain)
        return gain

    def _tire(self, s: State, energy: float, weight: float) -> None:
        s.needs["energy"] = max(0.0, s.needs["energy"] - energy)
        s.weight = max(min(s.weight, self._weight_base(s.phase)), s.weight - weight)

    def offer_game(self, s: State | None, game: str) -> None:
        """Il palco prepara un gioco (pallina, raccolta, da che parte guardo?)."""
        if game not in GAMES:
            raise MorikoError("usage")
        now = self._require_playful(s)
        self._event(s, "game_offered", now, game)

    def play(self, s: State | None, game: str, score: int) -> float:
        """Fine di una partita giocata sul palco: punteggio -> felicità. Restituisce il guadagno."""
        if game not in ("ball", "catch") or isinstance(score, bool) or not isinstance(score, int) \
                or not 0 <= score <= 10_000:
            raise MorikoError("usage")
        now = self._require_playful(s)
        p = self.cfg["play"]
        raw = min(p["ball_max"], score * p["ball_per_hit"]) if game == "ball" \
            else min(p["catch_max"], score * p["catch_per_point"])
        gain = self._play_gain(s, now, raw)
        self._tire(s, p["energy_cost"], p["weight_loss"])
        self._event(s, "played", now, f"{game}_{score}")
        return gain

    def guess(self, s: State | None, side: str) -> tuple[str, bool]:
        """Un turno di "da che parte guardo?": restituisce (dove ha guardato, indovinato)."""
        if side not in SIDES:
            raise MorikoError("usage")
        now = self._require_playful(s)
        p = self.cfg["play"]
        looked = self._rand(s).choice(SIDES)
        win = looked == side
        self._play_gain(s, now, p["guess_win"] if win else p["guess_lose"])
        self._tire(s, p["guess_energy"], 0)
        self._event(s, "guessed", now, f"{looked}_{'win' if win else 'lose'}")
        return looked, win

    def nap_minutes_left(self, s: State) -> int:
        if s.nap_until is None:
            return 0
        return max(1, math.ceil((s.nap_until - self.clock.now()) / 60))

    def nap(self, s: State | None) -> int:
        """Pisolino di giorno: dorme per nap.minutes e recupera nap.energy. Minuti."""
        now = self._require_awake_spirit(s)
        nap = self.cfg["nap"]
        if s.needs["energy"] >= nap["max_energy"]:
            raise MorikoError("not_tired", energy=nap["max_energy"])
        s.asleep = True
        s.nap_until = now + nap["minutes"] * 60
        self._event(s, "napped", now, str(int(nap["minutes"])))
        return int(nap["minutes"])

    # --- cibo preferito, buonanotte, orticello --------------------------------------

    def favorite_food(self, s: State) -> str:
        """Il cibo preferito, fisso per ogni spiritello (dal suo seme), da scoprire."""
        digest = hashlib.sha256(f"{s.rng_seed}:favorite".encode()).digest()
        return FOODS[digest[0] % len(FOODS)]

    def story(self, s: State | None) -> None:
        """La storia della buonanotte: una per sera, dal tramonto fino al risveglio."""
        now = self._require_awake_spirit(s, allow_asleep=True)
        if s.nap_until is not None:
            raise MorikoError("napping", minutes=self.nap_minutes_left(s))
        if not (self.is_dusk(now) or self.is_night(now)):
            raise MorikoError("not_evening", time=self.cfg["sleep"]["dusk"])
        if s.last_story_at is not None and 0 <= now - s.last_story_at < 12 * HOUR:
            raise MorikoError("story_told")
        s.last_story_at = now
        s.needs["happiness"] = min(100.0, s.needs["happiness"] + self.cfg["story"]["happiness"])
        self._event(s, "story", now)

    def plant(self, s: State | None) -> None:
        now = self._require_awake_spirit(s)
        if s.plant_stage:
            raise MorikoError("already_planted")
        s.plant_stage, s.plant_growth, s.watered_until = 1, 0.0, None
        self._event(s, "planted", now)

    def water(self, s: State | None) -> None:
        now = self._require_awake_spirit(s)
        g = self.cfg["garden"]
        if not s.plant_stage:
            raise MorikoError("no_plant")
        if s.plant_stage == 4:
            raise MorikoError("plant_bloomed")
        if s.watered_until is not None and s.watered_until - now > g["water_hours"] * HOUR / 2:
            raise MorikoError("not_thirsty")
        s.watered_until = now + g["water_hours"] * HOUR
        s.needs["happiness"] = min(100.0, s.needs["happiness"] + g["happiness"])
        self._event(s, "watered", now)

    def harvest(self, s: State | None) -> None:
        """Il fiore sbocciato va nella collezione dei tesoretti; si può seminare di nuovo."""
        now = self._require_awake_spirit(s)
        if s.plant_stage != 4:
            raise MorikoError("not_bloomed")
        s.plant_stage, s.plant_growth, s.watered_until = 0, 0.0, None
        s.needs["happiness"] = min(100.0, s.needs["happiness"]
                                   + self.cfg["garden"]["harvest_happiness"])
        if len(s.found) < MAX_FOUND:
            s.found.append("flower")
        self._event(s, "harvested", now)

    def plant_thirsty(self, s: State) -> bool:
        return 1 <= s.plant_stage <= 3 and (s.watered_until is None
                                            or self.clock.now() > s.watered_until)

    # --- vacanza ----------------------------------------------------------------

    def vacation(self, s: State | None, on: bool) -> None:
        """Lo affida alla baby-sitter del bosco (il suo tempo si ferma) o lo riporta a casa."""
        if not on:
            if s is None or s.away_since is None:
                raise MorikoError("not_away")
            now = self.effective_now(s)
            s.away_since = None
            self._event(s, "vacation", now, "end")
            return
        now = self._require_awake_spirit(s, allow_asleep=True)
        s.nap_until = None                    # il pisolino finisce: lo riprende al ritorno
        if s.asleep and not self.is_night(now):
            s.asleep = False
        s.away_since = now
        self._event(s, "vacation", now, "start")

    def set_light(self, s: State | None, on: bool) -> None:
        now = self._require_awake_spirit(s, allow_asleep=True)
        s.light_on = on
        self._event(s, "light", now, "on" if on else "off")

    def goodbye(self, s: State | None) -> None:
        if s is None:
            raise MorikoError("no_spirit")
        if s.phase == "gone":
            raise MorikoError("gone")
        if s.phase != "farewell_ready":
            raise MorikoError("not_ready_goodbye")
        self._leave(s, self.effective_now(s), "farewell")

    def can_lay_egg(self, s: State | None) -> None:
        if s is not None and s.phase != "gone":
            raise MorikoError("already_alive")

    # --- vista per le interfacce ------------------------------------------------

    def mood(self, s: State) -> str:
        if s.phase == "gone":
            return "gone"
        if s.phase == "egg":
            return "egg"
        if s.phase == "farewell_ready":
            return "waiting"
        if s.away_since is not None:
            return "away"
        if s.asleep:
            return "asleep"
        if s.sick_since is not None:
            return "sick"
        n = s.needs
        if min(n["satiety"], n["happiness"]) < self.cfg["needs"]["low"]:
            return "sad"
        avg = (n["satiety"] + n["happiness"] + n["hygiene"]) / 3
        if avg >= 70:
            return "happy"
        if avg >= 40:
            return "calm"
        return "bored"

    def alerts(self, s: State) -> list[str]:
        if s.phase == "farewell_ready":
            return ["goodbye"]
        if s.phase not in LIVING_PHASES or s.away_since is not None:
            return []
        low = self.cfg["needs"]["low"]
        out = []
        if s.sick_since is not None:
            out.append("sick")
        if s.needs["satiety"] < low:
            out.append("hungry")
        if s.poops:
            out.append("poop")
        if s.needs["hygiene"] < low:
            out.append("dirty")
        if s.needs["happiness"] < low:
            out.append("sad")
        if s.needs["energy"] < low:
            out.append("tired")
        if s.asleep and s.light_on and s.nap_until is None:
            out.append("light")
        return out

    def animation(self, s: State) -> str:
        """Animazione suggerita al palco (nome in sprites.json)."""
        if s.phase == "egg":
            wobble = self.cfg["time"]["egg_wobble_minutes"] * 60
            end = s.phase_started_at + self.phase_duration("egg")
            return "wobble" if self.clock.now() >= end - wobble else "idle"
        mood = self.mood(s)
        if lines_mod.has_anim(s.form, "glow") and mood in ("happy", "calm", "bored") \
                and self.is_dusk(self.clock.now()):
            return "glow"
        return {"asleep": "sleep", "sick": "sick", "sad": "sad", "waiting": "wave",
                "happy": "idle", "calm": "idle", "bored": "idle"}.get(mood, "idle")

    def status(self, s: State | None, notices: list[str] | None = None) -> dict:
        """Dizionario stabile (schema 1) per --json e per le interfacce."""
        base = {"schema": 1, "notices": list(notices or [])}
        if s is None:
            return {**base, "phase": "none"}
        now = self.clock.now()
        end = s.left_at if s.phase == "gone" else max(now, s.last_tick)
        duration = self.phase_duration(s.phase)
        return {
            **base,
            "spirit_id": s.spirit_id,
            "phase": s.phase,
            "form": s.form,
            "line": s.line,
            "season": self.season(),
            "born_at": int(s.born_at),
            "age_seconds": int(max(0.0, end - s.born_at)),
            "phase_ends_at": int(s.phase_started_at + duration) if duration else None,
            "needs": {k: round(s.needs[k]) for k in NEEDS},
            "weight": round(s.weight, 1),
            "mood": self.mood(s),
            "animation": self.animation(s),
            "sick": s.sick_since is not None,
            "asleep": s.asleep,
            "napping": s.nap_until is not None,
            "nap_ends_at": int(s.nap_until) if s.nap_until is not None else None,
            "away": s.away_since is not None,
            "favorite_food": self.favorite_food(s) if s.favorite_known else None,
            "garden": {"stage": s.plant_stage, "thirsty": self.plant_thirsty(s)},
            "story_told": s.last_story_at is not None
                          and 0 <= max(now, s.last_tick) - s.last_story_at < 12 * HOUR,
            "away_since": int(s.away_since) if s.away_since is not None else None,
            "light_on": s.light_on,
            "poops": [{"id": p["id"], "x": p["x"]} for p in s.poops],
            "care_mistakes": s.care_mistakes,
            "alerts": self.alerts(s),
            "clock_behind": now < s.last_tick,
            "left_at": int(s.left_at) if s.left_at is not None else None,
            "leave_reason": s.leave_reason,
            "events": [dict(e, at=int(e["at"])) for e in s.events],
        }
