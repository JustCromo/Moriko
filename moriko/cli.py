"""CLI `moriko`: un solo comando, --json stabile, uscita 0 (ok) / 1 (non adesso) / 2 (errore)."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import config as config_mod
from .app import App
from .clock import Clock, FakeClock
from .errors import MorikoError
from . import __version__
from .i18n import Texts
from .state import MAX_TS, MIN_TS, NEEDS

JSON_SCHEMA = 1


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # argparse esce con 2: noi con la nostra frase
        raise MorikoError("usage", detail=message)


def _lang(cfg: dict | None) -> str:
    env = os.environ.get("MORIKO_LANG", "")
    if env in config_mod.LANGUAGES:
        return env
    return cfg["language"] if cfg else config_mod.system_language()


def build_parser(t: Texts) -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help=t("help.json"))
    common.add_argument("--now", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    p = _Parser(prog="moriko", description=t("help.description"), parents=[common])
    p.add_argument("--version", action="version", version=f"moriko {__version__}")
    sub = p.add_subparsers(dest="cmd", parser_class=_Parser)

    def add(name: str, help_key: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, help=t(help_key), parents=[common])

    add("status", "help.status")
    add("feed", "help.feed").add_argument("food", choices=config_mod.FOODS,
                                          help=t("help.food"))
    add("clean", "help.clean").add_argument("poop", nargs="?", default="all",
                                            help=t("help.poop_id"))
    add("bathe", "help.bathe")
    add("shower", "help.shower")
    add("medicine", "help.medicine")
    add("pet", "help.pet")
    play = add("play", "help.play")
    play.add_argument("game", choices=("ball", "catch", "guess"))
    play.add_argument("side", nargs="?", choices=("left", "right"), help=t("help.side"))
    add("nap", "help.nap")
    add("light", "help.light").add_argument("onoff", choices=("on", "off"))
    add("vacation", "help.vacation").add_argument("onoff", choices=("on", "off"))
    add("story", "help.story")
    add("garden", "help.garden").add_argument("what", choices=("plant", "water", "harvest"))
    add("treasures", "help.treasures")
    add("backup", "help.backup").add_argument("file", help=t("help.file"))
    restore = add("restore", "help.restore")
    restore.add_argument("file", help=t("help.file"))
    restore.add_argument("--replace", action="store_true", help=t("help.replace"))
    add("goodbye", "help.goodbye")
    add("egg", "help.egg")
    add("album", "help.album")
    add("stage", "help.stage")
    add("panel", "help.panel")
    add("view", "help.view")
    add("config", "help.config").add_argument("what", nargs="?", default="check",
                                              choices=("check", "show", "path"),
                                              help=t("help.config_what"))
    return p


def _clock(args: argparse.Namespace) -> Clock:
    now = getattr(args, "now", None)
    if now is None:
        return Clock()
    if os.environ.get("MORIKO_DEV") != "1":
        raise MorikoError("usage", detail="--now")
    try:
        ts = float(now)
    except ValueError:
        raise MorikoError("bad_time") from None
    if not MIN_TS <= ts <= MAX_TS:
        raise MorikoError("bad_time")
    return FakeClock(ts)


# --- uscita leggibile ---------------------------------------------------------

def fmt_duration(t: Texts, seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} {t('unit.days')} {hours} {t('unit.hours')}"
    if hours:
        return f"{hours} {t('unit.hours')} {minutes} {t('unit.minutes')}"
    return f"{minutes} {t('unit.minutes')}"


def _bar(value: int) -> str:
    filled = round(value / 10)
    return "█" * filled + "░" * (10 - filled)


def render_status(t: Texts, st: dict, now: float) -> str:
    if st["phase"] == "none":
        return t("status.none")
    name = t("form." + st["form"])
    if st["phase"] == "gone":
        return t("status.gone", name=name, reason=t(f"reason.{st['leave_reason']}"))
    lines = [f"{name} ({t('phase.' + st['phase'])})"]
    if st["phase"] == "egg":
        lines.append(f"{t('status.hatch_in')}: {fmt_duration(t, st['phase_ends_at'] - now)}")
        return "\n".join(lines)
    lines.append(f"{t('status.age')}: {fmt_duration(t, st['age_seconds'])} · "
                 f"{t('status.mood')}: {t('mood.' + st['mood'])} · "
                 f"{t('status.weight')}: {st['weight']:g} {t('unit.grams')}")
    # gli errori di cura restano segreti (solo in --json): chi diventerà è una sorpresa
    width = max(len(t(f"need.{k}")) for k in NEEDS)
    for k in NEEDS:
        v = st["needs"][k]
        lines.append(f"  {t('need.' + k):<{width}}  {_bar(v)} {v:3d}")
    g = st.get("garden") or {}
    if g.get("stage"):
        lines.append(f"{t('action.garden')}: {t('plant.stage_' + str(g['stage']))}"
                     + (f" · {t('status.thirsty')}" if g.get("thirsty") else ""))
    if st.get("favorite_food"):
        lines.append(t("status.favorite", food=t("food." + st["favorite_food"])))
    light = t("status.light_on") if st["light_on"] else t("status.light_off")
    lines.append(f"{t('status.poops')}: {len(st['poops'])} · {t('status.light')}: {light}")
    if st.get("away"):
        lines.append(t("status.away"))
    if st["alerts"]:
        lines.append(f"{t('status.alerts')}: " + ", ".join(t(f"alert.{a}") for a in st["alerts"]))
    if st["clock_behind"]:
        lines.append(t("status.clock_behind"))
    return "\n".join(lines)


def render_album(t: Texts, entries: list[dict]) -> str:
    if not entries:
        return t("album.empty")
    out = []
    for e in entries:
        out.append(t("album.line", form=t(f"form.{e['form']}"),
                     phase=t(f"phase.{e['final_phase']}"),
                     days=int((e["left_at"] - e["born_at"]) // 86400),
                     unit_days=t("unit.days"), reason=t(f"reason.{e['reason']}")))
    return "\n".join(out)


# --- comandi ------------------------------------------------------------------

def _run(args: argparse.Namespace, t: Texts, cfg: dict) -> tuple[str, dict]:
    """Restituisce (testo per l'utente, dati per --json)."""
    cmd = args.cmd or "status"
    if cmd == "config":
        path = config_mod.config_path()
        if args.what == "path":
            return str(path), {"path": str(path)}
        if args.what == "show":
            return json.dumps(cfg, indent=2, ensure_ascii=False), {"config": cfg}
        key = "config.ok" if path.exists() else "config.defaults"
        return t(key, path=path), {"path": str(path), "exists": path.exists()}

    clock = _clock(args)
    app = App(cfg=cfg, clock=clock)

    if cmd == "album":
        entries, notices = app.album()
        return render_album(t, entries), {"album": entries, "notices": notices}

    if cmd == "treasures":
        counts = app.treasures()
        lines = [f"{t('treasure.' + k)}: {v}" for k, v in counts.items() if v]
        return "\n".join(lines) or t("treasures.empty"), {"treasures": counts}

    if cmd == "status":
        st = app.status()
        return render_status(t, st, clock.now()), {"status": st}

    if cmd == "view":
        from .stage import sprites as sprites_mod
        from .ui import viewmodel as vm
        sdir = cfg["stage"]["sprites_dir"]
        try:
            sprites = sprites_mod.load(sdir or None)
        except sprites_mod.SpriteError as exc:
            raise MorikoError("sprites_invalid", detail=str(exc)) from None
        st = app.status()
        view = vm.build(st, t, cfg, clock.now())
        text = "\n".join(x for x in (view.title, view.subtitle, view.message) if x)
        return text, {"view": vm.export(view, sprites, t)}

    if cmd == "feed":
        _, st = app.feed(args.food)
        msg = t("ok.feed", food=t(f"food.{args.food}"))
    elif cmd == "clean":
        poop_id = None
        if args.poop != "all":
            if not args.poop.isdigit() or not 0 < int(args.poop) < 2**53:
                raise MorikoError("usage", detail=args.poop)
            poop_id = int(args.poop)
        count, st = app.clean(poop_id)
        msg = t("ok.clean", count=count)
        return msg, {"result": count, "status": st}
    elif cmd == "bathe":
        _, st = app.bathe()
        msg = t("ok.bathe")
    elif cmd == "shower":
        how, st = app.shower()
        return t(f"ok.shower_{how}"), {"result": how, "status": st}
    elif cmd == "medicine":
        cured, st = app.medicine()
        msg = t("ok.medicine_cured" if cured else "ok.medicine_more")
        return msg, {"result": cured, "status": st}
    elif cmd == "play":
        if args.game == "guess" and args.side:
            (looked, win), st = app.guess(args.side)
            msg = t("ok.guess_win" if win else "ok.guess_lose", side=t(f"side.{looked}"))
            return msg, {"result": {"looked": looked, "win": win}, "status": st}
        if args.side:
            raise MorikoError("usage")
        _, st = app.offer_game(args.game)
        return t(f"ok.offered_{args.game}"), {"result": "offered", "status": st}
    elif cmd == "pet":
        reaction, st = app.pet()
        return t(f"ok.pet_{reaction}"), {"result": reaction, "status": st}
    elif cmd == "nap":
        minutes, st = app.nap()
        return t("ok.nap", minutes=minutes), {"result": minutes, "status": st}
    elif cmd == "light":
        _, st = app.light(args.onoff == "on")
        msg = t(f"ok.light_{args.onoff}")
    elif cmd == "story":
        _, st = app.story()
        msg = t("ok.story")
    elif cmd == "garden":
        _, st = getattr(app, args.what)()
        msg = t(f"ok.{args.what}")
    elif cmd == "vacation":
        _, st = app.vacation(args.onoff == "on")
        msg = t(f"ok.vacation_{args.onoff}")
    elif cmd == "backup":
        path = os.path.abspath(os.path.expanduser(args.file))
        st = app.backup(path)
        return t("ok.backup", path=path), {"result": path, "status": st}
    elif cmd == "restore":
        st = app.restore(os.path.abspath(os.path.expanduser(args.file)), args.replace)
        msg = t("ok.restore")
    elif cmd == "goodbye":
        _, st = app.goodbye()
        msg = t("ok.goodbye")
    elif cmd == "egg":
        _, st = app.egg()
        msg = t("ok.egg", minutes=f"{cfg['time']['egg_minutes']:g}")
    else:  # pragma: no cover - argparse lo impedisce
        raise MorikoError("usage", detail=cmd)
    return msg, {"result": None, "status": st}


def _save_crash() -> str:
    """Scrive l'ultimo errore imprevisto in ~/.local/state/moriko/last-error.txt (0600)."""
    import traceback
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"),
                                                            ".local", "state")
    path = os.path.join(base, "moriko", "last-error.txt")
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc()[-20_000:])
    except OSError:
        return "-"
    return path


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    want_json = "--json" in argv
    cfg = None
    t = Texts(_lang(None))
    try:
        cfg = config_mod.load()
        t = Texts(_lang(cfg))
        args = build_parser(t).parse_args(argv)
        want_json = getattr(args, "json", False)
        if args.cmd == "panel":
            from .ui.launch import run_panel
            return run_panel(cfg)
        if args.cmd == "stage":
            from .stage.launch import run as run_stage
            return run_stage(cfg)
        text, data = _run(args, t, cfg)
    except MorikoError as err:
        message = t(f"error.{err.code}", **err.values)
        if want_json:
            print(json.dumps({"schema": JSON_SCHEMA, "ok": False,
                              "error": {"code": err.code, "message": message}},
                             ensure_ascii=False))
        else:
            print(f"moriko: {message}", file=sys.stderr)
        return err.exit_code
    except OSError as exc:
        message = t("error.state_unreadable", path=exc.filename or "?",
                    detail=exc.strerror or str(exc))
        if want_json:
            print(json.dumps({"schema": JSON_SCHEMA, "ok": False,
                              "error": {"code": "state_unreadable", "message": message}},
                             ensure_ascii=False))
        else:
            print(f"moriko: {message}", file=sys.stderr)
        return 2
    except SystemExit as exc:  # --help
        return int(exc.code or 0)
    except Exception:              # mai un traceback a schermo: una frase, i dettagli su file
        path = _save_crash()
        message = t("error.internal", path=path)
        if want_json:
            print(json.dumps({"schema": JSON_SCHEMA, "ok": False,
                              "error": {"code": "internal", "message": message}},
                             ensure_ascii=False))
        else:
            print(f"moriko: {message}", file=sys.stderr)
        return 2

    if want_json:
        print(json.dumps({"schema": JSON_SCHEMA, "ok": True, "command": args.cmd or "status",
                          **data}, ensure_ascii=False))
    else:
        notices = data.get("notices") or data.get("status", {}).get("notices") or []
        for n in notices:
            print(f"moriko: {t('notice.' + n)}", file=sys.stderr)
        print(text)
    return 0
