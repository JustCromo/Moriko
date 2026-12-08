"""Cosa mostrano l'app Moriko e l'isola, deciso in Python puro (testabile senza schermo).

Principi:
- mostrare solo ciò che serve adesso: poche azioni, raggruppate (Cibo, Pulizia), ognuna con
  la sua icona, mai due pulsanti con la stessa immagine;
- l'azione che risolve l'avviso più urgente è evidenziata, anche dentro il suo gruppo;
- ciò che ora non si può fare resta visibile ma spento, con il motivo scritto;
- ogni azione porta il proprio comando (`moriko <comando...>`): app, isola e CLI fanno
  esattamente la stessa cosa.
"""

from __future__ import annotations

import datetime
import time
from dataclasses import dataclass, replace

from .. import lines as lines_mod
from .. import seasons as seasons_mod
from ..config import FOODS
from ..state import NEEDS

# icone: nome in "icons" di sprites.json, oppure "obj:<oggetto>" (primo fotogramma)
NEED_ICONS = {"satiety": "feed", "happiness": "obj:heart", "hygiene": "obj:shower",
              "energy": "obj:zzz", "health": "medicine"}
# Icone nuove: finché gli sprite non ci sono, si usa un'immagine che c'è già.
ICON_FALLBACK = {"story": "obj:heart", "garden": "obj:leaf_falling", "seed": "obj:food_acorn",
                 "watering_can": "obj:food_dew", "bloom": "obj:heart"}
TREASURE_EMOJI = {"pebble": "🪨", "feather": "🪶", "flower": "🌼", "pinecone": "🌲",
                  "clover": "🍀", "crystal": "💎"}
STAGE_GAMES = ("ball", "catch", "guess")   # giochi del palco, nell'ordine del menu
ALERT_ICONS = {"sick": "medicine", "hungry": "feed", "poop": "obj:poop", "dirty": "obj:shower",
               "sad": "obj:heart", "tired": "obj:zzz", "light": "light", "goodbye": "goodbye"}


def duration(t, seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} {t('unit.days')} {hours} {t('unit.hours')}"
    if hours:
        return f"{hours} {t('unit.hours')} {minutes} {t('unit.minutes')}"
    return f"{minutes} {t('unit.minutes')}"


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    icon: str
    command: tuple[str, ...] | None = None     # None per i gruppi
    enabled: bool = True
    highlight: bool = False
    hint: str = ""                              # perché è spento
    children: tuple["Action", ...] = ()         # gruppo: Cibo, Pulizia


@dataclass(frozen=True)
class Need:
    id: str
    label: str
    value: int
    level: str                                  # "ok", "low" o "critical"
    icon: str


@dataclass(frozen=True)
class View:
    kind: str                                   # "none", "egg", "living", "farewell", "away", "gone"
    title: str
    subtitle: str
    form: str | None = None
    animation: str = "idle"
    mood: str = ""
    message: str = ""
    alerts: tuple[str, ...] = ()
    alert_ids: tuple[str, ...] = ()
    needs: tuple[Need, ...] = ()
    actions: tuple[Action, ...] = ()
    details: tuple[tuple[str, str], ...] = ()
    sky: str = "day"                            # "day", "dusk", "night" o "dark" (luce spenta)
    bubble: str = ""                            # cosa "dice" nel fumetto
    bubble_icon: str = ""                       # icona del fumetto (quella dell'avviso)
    news_id: int = 0                            # notizia recente (evoluzione): si mostra una volta
    news: str = ""
    line: str = ""                              # linea evolutiva: sceglie il paesaggio
    season: str = "spring"                      # stagione del calendario del bosco
    plant: int = 0                              # orticello: 0 niente, 1..4 seme..fiore
    thirsty: bool = False                       # l'orticello ha sete
    watering: bool = False                      # appena annaffiato: si vede l'annaffiatoio


NEWS_SECONDS = 15 * 60
# Tutte le forme da collezionare (uova escluse), linea per linea, come in sprites.json.
COLLECTION = tuple(f for f in lines_mod.FORMS if f not in lines_mod.EGG_FORMS)


def news(status: dict, t, now: float) -> tuple[int, str]:
    """L'ultima evoluzione con cambio di forma, se recente: (id dell'evento, frase)."""
    for e in reversed(status.get("events") or []):
        if e.get("type") != "evolved":
            continue
        old, _, new = (e.get("detail") or "").partition("_")
        if new not in COLLECTION or old not in COLLECTION or not 0 <= now - e["at"] < NEWS_SECONDS:
            return 0, ""
        return e["id"], t("news.evolved", old=t(f"form.{old}"), new=t(f"form.{new}"))
    return 0, ""


def seen_forms(entries: list[dict], status: dict | None = None) -> set[str]:
    """Forme già viste: ogni spiritello passa dal cucciolo e dal giovane della sua linea
    prima di diventare adulto."""
    forms = [e.get("form") for e in entries]
    if status and status.get("form"):
        forms.append(status["form"])
    seen: set[str] = set()
    for f in forms:
        seen.update(lines_mod.lineage(f) if isinstance(f, str) else ())
    return seen & set(COLLECTION)


def collection(entries: list[dict], status: dict | None, t) -> list[tuple[str, str, bool]]:
    """(forma, nome o '???', già vista) per tutte le forme, nell'ordine di crescita."""
    seen = seen_forms(entries, status)
    return [(f, t(f"form.{f}") if f in seen else "???", f in seen) for f in COLLECTION]


MOMENT_SECONDS = 120


def recent_moment(status: dict, t, now: float) -> str:
    """Frase per un bel momento degli ultimi due minuti (cibo preferito, tesoretto, fiore)."""
    for e in reversed(status.get("events") or []):
        if not 0 <= now - e["at"] < MOMENT_SECONDS:
            return ""
        if e["type"] == "favorite":
            return t("bubble.favorite")
        if e["type"] == "found" and e.get("detail") in TREASURE_EMOJI:
            d = e["detail"]
            return t("bubble.found", item=f"{t('treasure.' + d)} {TREASURE_EMOJI[d]}")
        if e["type"] == "bloomed":
            return t("bubble.bloomed")
        if e["type"] == "story":
            return t("bubble.story")
    return ""


WATERING_SECONDS = 4.0


def season(status: dict, cfg: dict, now: float) -> tuple[str, int]:
    """(stagione, giorni rimasti): dallo stato se c'è, altrimenti dall'ora locale."""
    s = status.get("season")
    if isinstance(s, dict) and s.get("name") in seasons_mod.SEASONS:
        return s["name"], int(s.get("days_left") or 1)
    return seasons_mod.season_at(datetime.date.fromtimestamp(now), cfg["seasons"]["days"])


def just_watered(status: dict, now: float) -> bool:
    for e in reversed(status.get("events") or []):
        if e.get("type") == "watered":
            return 0 <= now - e["at"] < WATERING_SECONDS
    return False


def sky(cfg: dict, now: float, asleep: bool = False, light_on: bool = True) -> str:
    """Il cielo dello schermo dell'app: segue il sonno e l'ora del tramonto."""
    if asleep:
        return "night" if light_on else "dark"
    lt = time.localtime(now)
    minutes = lt.tm_hour * 60 + lt.tm_min
    dusk = _hhmm(cfg["sleep"]["dusk"])
    start = _hhmm(cfg["sleep"]["start"])
    end = _hhmm(cfg["sleep"]["end"])
    if dusk <= minutes < start:
        return "dusk"
    if minutes >= start or minutes < end:
        return "night"
    return "day"


def _hhmm(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _build(status: dict, t, cfg: dict, now: float) -> View:
    phase = status.get("phase", "none")
    egg = Action("egg", t("action.egg"), "egg", ("egg",), highlight=True)

    if phase == "none":
        return View("none", t("app.name"), t("panel.empty"), form=lines_mod.EGG_FORMS[0],
                    message=t("panel.empty_hint"), actions=(egg,), sky=sky(cfg, now),
                    bubble=t("bubble.none"), bubble_icon="egg")

    form = status["form"]
    title = t(f"form.{form}")
    if phase == "gone":
        msg = t("panel.gone", name=title, reason=t(f"reason.{status['leave_reason']}"))
        return View("gone", title, _capital(t("phase.gone")), form=form, message=msg,
                    actions=(egg,), sky=sky(cfg, now), bubble=t("bubble.gone"))

    if phase == "egg":
        left = duration(t, (status.get("phase_ends_at") or now) - now)
        return View("egg", title, _capital(t("phase.egg")), form=form,
                    animation=status["animation"], message=t("panel.hatch_in", time=left),
                    sky=sky(cfg, now), bubble=t("bubble.egg"))

    subtitle = f"{_capital(t('phase.' + phase))} · {duration(t, status['age_seconds'])}"
    if phase == "farewell_ready":
        bye = Action("goodbye", t("action.goodbye"), "goodbye", ("goodbye",), highlight=True)
        return View("farewell", title, subtitle, form=form, animation=status["animation"],
                    mood=t("face.waiting"), message=t("panel.farewell"),
                    actions=(bye,), sky=sky(cfg, now), bubble=t("bubble.farewell"),
                    bubble_icon="goodbye")

    if status.get("away"):
        fmt = "%m/%d" if getattr(t, "lang", "") == "en" else "%d/%m"   # inglese (US): mese/giorno
        since = time.strftime(fmt, time.localtime(status.get("away_since") or now))
        home = Action("vacation", t("action.vacation_off"), "goodbye", ("vacation", "off"),
                      highlight=True)
        return View("away", title, subtitle, form=form, animation="wave",
                    mood=t("face.away"), message=t("panel.away", since=since),
                    actions=(home,), sky=sky(cfg, now), bubble=t("bubble.away"))

    alerts = tuple(status.get("alerts", []))
    asleep = status.get("asleep", False)
    napping = status.get("napping", False)
    if napping:
        left = max(1, -(-(status["nap_ends_at"] - int(now)) // 60))
        sleeping = t("panel.napping", minutes=left)
    else:
        sleeping = t("panel.sleeping", wake=cfg["sleep"]["end"]) if asleep else ""

    # Cibo: i tre cibi
    fav = status.get("favorite_food")         # scoperto: ha il cuoricino
    foods = tuple(Action(f"food_{f}", _capital(t(f"food.{f}")) + (" ♥" if f == fav else ""),
                         f"obj:food_{f}", ("feed", f), enabled=not asleep, hint=sleeping)
                  for f in FOODS)
    feed = Action("feed", t("action.feed"), "feed", enabled=not asleep, hint=sleeping,
                  highlight=not asleep and "hungry" in alerts, children=foods)

    # Pulizia: cacche e doccia
    n_poops = len(status.get("poops", []))
    poop = Action("poop", t("action.poop_n", count=n_poops) if n_poops else t("action.poop"),
                  "obj:poop", ("clean",), enabled=n_poops > 0,
                  highlight="poop" in alerts and n_poops > 0,
                  hint="" if n_poops else t("panel.nothing_to_clean"))
    shower = Action("shower", t("action.bathe"), "obj:shower", ("shower",), enabled=not asleep,
                    highlight=not asleep and "dirty" in alerts, hint=sleeping)
    clean = Action("clean", t("action.clean_group"), "clean",
                   enabled=poop.enabled or shower.enabled,
                   highlight=poop.highlight or shower.highlight,
                   hint="" if (poop.enabled or shower.enabled) else sleeping,
                   children=(poop, shower))

    # Gioca: i giochi del palco
    p = cfg["play"]
    sick = status.get("sick", False)
    tired = status["needs"]["energy"] < p["min_energy"]
    no_play = sleeping or (t("error.too_sick") if sick else t("error.too_tired") if tired else "")
    icons = {"ball": "obj:ball", "catch": "obj:leaf_falling", "guess": f"char:{form}/look"}
    games = [(g, icons[g]) for g in STAGE_GAMES]
    children = tuple(Action(f"game_{g}", t(f"game.{g}"), icon, ("play", g), enabled=not no_play,
                            hint=no_play) for g, icon in games)
    play = Action("play", t("action.play"), "play", enabled=not no_play, hint=no_play,
                  highlight=not no_play and "sad" in alerts, children=children)

    actions = [feed, clean, play]

    # Orticello: semina, annaffia, raccogli (solo quello che si può fare adesso)
    garden = status.get("garden") or {"stage": 0, "thirsty": False}
    stage = garden["stage"]
    if stage == 0:
        g_children = (Action("plant", t("action.plant"), "seed", ("garden", "plant"),
                             enabled=not asleep, hint=sleeping),)
    elif stage == 4:
        g_children = (Action("harvest", t("action.harvest"), "bloom", ("garden", "harvest"),
                             enabled=not asleep, highlight=True, hint=sleeping),)
    else:
        g_children = (Action("water", t("action.water"), "watering_can", ("garden", "water"),
                             enabled=not asleep and garden["thirsty"],
                             highlight=garden["thirsty"],
                             hint=sleeping or ("" if garden["thirsty"]
                                               else t("error.not_thirsty"))),)
    actions.append(Action("garden", t("action.garden"), "garden",
                          enabled=any(c.enabled for c in g_children),
                          highlight=not asleep and any(c.highlight for c in g_children),
                          hint=sleeping, children=g_children))

    # Buonanotte: dal tramonto, una storia per sera
    if sky(cfg, now) in ("dusk", "night") and not napping:
        told = status.get("story_told", False)
        actions.append(Action("story", t("action.story"), "story", ("story",),
                              enabled=not told, hint=t("error.story_told") if told else ""))
    if status.get("sick"):
        actions.append(Action("medicine", t("action.medicine"), "medicine", ("medicine",),
                              highlight=True))
    light_on = status.get("light_on", True)
    if not asleep or napping:     # di giorno il posto della luce è del pisolino
        nap = cfg["nap"]
        rested = status["needs"]["energy"] >= nap["max_energy"]
        actions.append(Action("nap", t("action.nap"), "obj:zzz", ("nap",),
                              enabled=not asleep and not rested,
                              highlight=not asleep and "tired" in alerts,
                              hint=sleeping or (t("error.not_tired", energy=nap["max_energy"])
                                                if rested else "")))
    else:
        actions.append(Action("light", t("action.light_off") if light_on else t("action.light_on"),
                          "light", ("light", "off" if light_on else "on"),
                          highlight="light" in alerts))

    low, critical = cfg["needs"]["low"], cfg["needs"]["critical"]
    needs = tuple(
        Need(k, t(f"need.{k}"), status["needs"][k],
             "critical" if status["needs"][k] <= critical
             else "low" if status["needs"][k] < low else "ok", NEED_ICONS[k])
        for k in NEEDS)
    details = ((t("status.weight"), f"{status['weight']:g} {t('unit.grams')}"),)
    if stage:
        details += ((t("action.garden"), t(f"plant.stage_{stage}")
                     + (" 💧" if garden["thirsty"] else "")),)
    alert_texts = tuple(_capital(t(f"alert.{a}")) for a in alerts)
    news_id, news_text = news(status, t, now)
    # la nuvoletta parla in prima persona, con un tono tenero
    bubble = t(f"bubble.alert_{alerts[0]}") if alerts else t(f"bubble.{status['mood']}")
    moment = recent_moment(status, t, now)
    if moment:                                   # un momento speciale appena successo
        bubble = moment
    return View("living", title, subtitle, form=form, animation=status["animation"],
                mood=t(f"face.{status['mood']}"), message=sleeping,
                alert_ids=alerts, alerts=alert_texts,
                needs=needs, actions=tuple(actions), details=details,
                sky=sky(cfg, now, asleep and not napping, light_on), bubble=news_text or bubble,
                news_id=news_id, news=news_text,
                bubble_icon=ALERT_ICONS.get(alerts[0], "") if alerts else "")



def build(status: dict, t, cfg: dict, now: float) -> View:
    """La vista dell'app: quella di base più paesaggio, stagione e orticello."""
    v = _build(status, t, cfg, now)
    name, left = season(status, cfg, now)
    garden = status.get("garden") or {}
    alive = v.kind in ("living", "away")
    extra = dict(line=status.get("line") or "", season=name,
                 plant=int(garden.get("stage") or 0) if alive else 0,
                 thirsty=bool(garden.get("thirsty")) if alive else False,
                 watering=alive and just_watered(status, now))
    if v.kind == "living":
        when = (t("status.season_left_1") if left == 1
                else t("status.season_left_n", days=left))
        extra["details"] = v.details + ((t("status.season"),
                                         f"{t('season.' + name)} {seasons_mod.EMOJI[name]} · {when}"),)
        # il primo giorno di una stagione nuova, se non ha niente di più urgente da dire
        if left == cfg["seasons"]["days"] and v.bubble == t(f"bubble.{status.get('mood')}"):
            extra["bubble"] = t(f"bubble.season_{name}")
    return replace(v, **extra)

def dispatch(app, command) -> object:
    """Esegue un comando della vista (lo stesso della CLI) sull'App; restituisce il risultato."""
    name, args = command[0], list(command[1:])
    calls = {
        "feed": lambda: app.feed(args[0]),
        "clean": lambda: app.clean(None),
        "shower": app.shower,
        "medicine": app.medicine,
        "light": lambda: app.light(args[0] == "on"),
        "nap": app.nap,
        "play": lambda: app.guess(args[1]) if len(args) > 1 else app.offer_game(args[0]),
        "goodbye": app.goodbye,
        "egg": app.egg,
        "story": app.story,
        "garden": lambda: getattr(app, args[0])(),
        "vacation": lambda: app.vacation(args[0] == "on"),
    }
    result, _ = calls[name]()
    return result


def result_message(command, result, t) -> str:
    """Frase breve dopo un comando riuscito."""
    name, args = command[0], list(command[1:])
    if name == "feed":
        return t("ok.feed", food=t(f"food.{args[0]}"))
    if name == "clean":
        return t("ok.clean", count=result)
    if name == "shower":
        return t(f"ok.shower_{result}")
    if name == "medicine":
        return t("ok.medicine_cured" if result else "ok.medicine_more")
    if name == "light":
        return t(f"ok.light_{args[0]}")
    if name == "nap":
        return t("ok.nap", minutes=result)
    if name == "vacation":
        return t(f"ok.vacation_{args[0]}")
    if name == "garden":
        return t(f"ok.{args[0]}")
    if name == "egg":
        return t("ok.egg_short")
    if name == "play":
        if isinstance(result, tuple):
            looked, win = result
            return t("ok.guess_win" if win else "ok.guess_lose", side=t(f"side.{looked}"))
        return t(f"ok.offered_{args[0]}")
    return t(f"ok.{name}")


def album_rows(entries: list[dict], t) -> list[tuple[str, str, str]]:
    """(forma, titolo, descrizione) dal più recente."""
    rows = []
    for e in reversed(entries):
        days = int((e["left_at"] - e["born_at"]) // 86400)
        phase = "mature" if e["final_phase"] == "farewell_ready" else e["final_phase"]
        rows.append((e["form"], t(f"form.{e['form']}"),
                     t("panel.album_line", phase=t(f"phase.{phase}"),
                       days=days, reason=t(f"reason.{e['reason']}"))))
    return rows


# --- esportazione JSON per altre interfacce (isola Quickshell, barre) ------------------

def image(sprites, name: str) -> dict | None:
    """Percorso e misure di un'icona del menu, del primo fotogramma di un oggetto o di
    un'animazione del personaggio ("char:forma/animazione")."""
    if name.startswith("char:"):
        form, _, anim_name = name[5:].partition("/")
        a = sprites.anim(form, anim_name)
        return {"file": str(a.path), "frames": a.frames, "width": a.width, "height": a.height}
    if name.startswith("obj:"):
        obj = sprites.objects.get(name[4:])
        if obj is None:
            return None
        return {"file": str(obj.path), "frames": obj.frames, "width": obj.width,
                "height": obj.height}
    path = sprites.icons.get(name)
    if path is None:
        return image(sprites, ICON_FALLBACK[name]) if name in ICON_FALLBACK else None
    return {"file": str(path), "frames": 1, "width": 16, "height": 16}


def _export_action(a: Action, sprites) -> dict:
    return {"id": a.id, "label": a.label, "icon": image(sprites, a.icon),
            "command": list(a.command) if a.command else None, "enabled": a.enabled,
            "highlight": a.highlight, "hint": a.hint,
            "children": [_export_action(c, sprites) for c in a.children]}


def export(view: View, sprites, t) -> dict:
    """La vista in JSON: stessa logica dell'app. Le immagini vengono da sprites.json."""
    anim = None
    if view.form:
        a = sprites.anim(view.form, view.animation)
        anim = {"file": str(a.path), "frames": a.frames, "fps": a.fps, "loop": a.loop,
                "width": a.width, "height": a.height}
    first = view.alert_ids[0] if view.alert_ids else None
    return {
        "kind": view.kind, "title": view.title, "subtitle": view.subtitle,
        "mood": view.mood, "message": view.message, "form": view.form, "animation": anim,
        "alerts": [{"id": i, "text": txt} for i, txt in zip(view.alert_ids, view.alerts)],
        "alert_icon": image(sprites, ALERT_ICONS[first]) if first in ALERT_ICONS else None,
        "needs": [{"id": n.id, "label": n.label, "value": n.value, "level": n.level,
                   "icon": image(sprites, n.icon)} for n in view.needs],
        "actions": [_export_action(a, sprites) for a in view.actions],
        "details": [{"label": k, "value": v} for k, v in view.details],
        "season": view.season,
        "news": {"id": view.news_id, "text": view.news} if view.news_id else None,
        "open_app": {"label": t("action.open_app"), "command": ["panel"],
                     "icon": image(sprites, "stats")},
    }
