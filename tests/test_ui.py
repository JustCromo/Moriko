import os
import unittest
from unittest import mock

from moriko.errors import MorikoError
from moriko.i18n import Texts
from moriko.ui import launch as ui_launch
from moriko.ui import viewmodel as vm

from .helpers import DiskCase, EngineCase


class ViewModel(EngineCase):
    def setUp(self):
        super().setUp()
        self.t = Texts("it")

    def view(self, s):
        return vm.build(self.engine.status(s), self.t, self.cfg, self.clock.now())

    def ids(self, view):
        return [a.id for a in view.actions]

    def test_no_spirit_offers_only_the_egg(self):
        v = vm.build(self.engine.status(None), self.t, self.cfg, self.clock.now())
        self.assertEqual((v.kind, self.ids(v)), ("none", ["egg"]))
        self.assertTrue(v.actions[0].highlight)
        self.assertIn("tre settimane", v.message)

    def test_egg_shows_countdown_and_no_buttons(self):
        s = self.engine.new_egg("muschio")
        v = self.view(s)
        self.assertEqual((v.kind, v.actions, v.title), ("egg", (), "Ghiandino"))
        self.assertEqual(self.view(self.engine.new_egg("roccia")).title, "Geodino")
        self.assertEqual(v.message, "Si schiude tra 10 min.")

    def test_living_uses_form_name_not_a_custom_name(self):
        s = self.hatch()
        v = self.view(s)
        self.assertEqual(v.title, "Mokko")
        self.assertTrue(v.subtitle.startswith("Cucciolo · "))
        self.assertEqual(self.ids(v), ["feed", "clean", "play", "garden", "nap"])   # di giorno
        self.assertEqual([n.id for n in v.needs],
                         ["satiety", "happiness", "hygiene", "energy", "health"])
        feed, clean = v.actions[0], v.actions[1]
        self.assertEqual([c.command for c in feed.children],
                         [("feed", "berry"), ("feed", "acorn"), ("feed", "dew")])
        self.assertEqual([c.id for c in clean.children], ["poop", "shower"])

    def test_no_two_buttons_share_an_icon(self):
        s = self.hatch()
        s.sick_since = s.last_tick
        v = self.view(s)
        icons = [a.icon for a in v.actions]
        icons += [c.icon for a in v.actions for c in a.children]
        self.assertEqual(len(icons), len(set(icons)))

    def test_urgent_action_is_highlighted(self):
        s = self.hatch()
        s.needs["satiety"] = 5
        v = self.view(s)
        feed = v.actions[0]
        self.assertTrue(feed.highlight)
        self.assertIn("Ha fame", v.alerts)
        self.assertEqual(v.bubble, "Ho un languorino…")      # la nuvoletta parla in prima persona
        self.assertEqual(next(n for n in v.needs if n.id == "satiety").level, "critical")
        self.assertFalse(any(a.highlight for a in v.actions[1:]))

    def test_cleaning_group_shows_count_and_highlights_the_right_child(self):
        s = self.hatch()
        clean = self.view(s).actions[1]
        poop, shower = clean.children
        self.assertTrue(clean.enabled)               # la doccia si può sempre fare
        self.assertFalse(poop.enabled)
        self.assertTrue(poop.hint)
        s.poop_seq = 2
        s.poops = [{"id": i, "x": 0.5, "at": s.last_tick, "awake_minutes": 0, "counted": False}
                   for i in (1, 2)]
        clean = self.view(s).actions[1]
        poop, shower = clean.children
        self.assertEqual((poop.label, poop.enabled, poop.highlight),
                         ("Togli le cacche (2)", True, True))
        self.assertTrue(clean.highlight)
        self.assertFalse(shower.highlight)

    def test_play_group_and_why_it_is_off(self):
        s = self.hatch()
        play = {a.id: a for a in self.view(s).actions}["play"]
        self.assertEqual([c.command for c in play.children],
                         [("play", g) for g in vm.STAGE_GAMES])
        self.assertTrue(play.enabled)
        s.needs["energy"] = 5
        play = {a.id: a for a in self.view(s).actions}["play"]
        self.assertFalse(play.enabled)
        self.assertIn("stanco", play.hint)
        s.needs["energy"] = 80
        s.sick_since = s.last_tick
        play = {a.id: a for a in self.view(s).actions}["play"]
        self.assertIn("malato", play.hint)

    def test_medicine_only_when_sick(self):
        s = self.hatch()
        self.assertNotIn("medicine", self.ids(self.view(s)))
        s.sick_since = s.last_tick
        v = self.view(s)
        med = next(a for a in v.actions if a.id == "medicine")
        self.assertTrue(med.highlight)

    def test_asleep_disables_food_and_shower_with_reason(self):
        from .helpers import local_ts
        s = self.hatch()
        self.clock.set(local_ts(2026, 3, 2, 23, 0))
        self.engine.advance(s)
        v = self.view(s)
        by_id = {a.id: a for a in v.actions}
        self.assertFalse(by_id["feed"].enabled)
        self.assertFalse(by_id["clean"].enabled)     # niente cacche e niente doccia
        self.assertIn("07:30", by_id["feed"].hint)
        self.assertIn("07:30", by_id["clean"].hint)
        self.assertEqual(v.message, "Sta dormendo: si sveglia alle 07:30.")
        self.assertEqual((by_id["light"].label, by_id["light"].command),
                         ("Spegni la luce", ("light", "off")))
        self.assertTrue(by_id["light"].highlight)
        self.engine.set_light(s, False)
        light = {a.id: a for a in self.view(s).actions}["light"]
        self.assertEqual((light.command, light.highlight), (("light", "on"), False))

    def test_farewell_offers_only_goodbye(self):
        s = self.hatch()
        s.phase, s.form = "farewell_ready", "hotaruppi"
        v = self.view(s)
        self.assertEqual((v.kind, self.ids(v)), ("farewell", ["goodbye"]))
        self.assertTrue(v.actions[0].highlight)

    def test_gone_explains_and_offers_egg(self):
        s = self.hatch()
        self.step(s, days=5)
        v = self.view(s)
        self.assertEqual((v.kind, self.ids(v)), ("gone", ["egg"]))
        self.assertTrue(v.message.startswith("Mokko se n'è andato"))
        self.assertNotIn("moriko", v.message)   # nessun comando del terminale nell'app

    def test_every_label_has_a_text_in_both_languages(self):
        s = self.hatch()
        s.sick_since = s.last_tick
        for lang in ("it", "en"):
            v = vm.build(self.engine.status(s), Texts(lang), self.cfg, self.clock.now())
            for a in v.actions + tuple(c for a in v.actions for c in a.children):
                self.assertFalse(a.label.startswith(("action.", "food.")), a.label)

    def test_result_messages(self):
        t = self.t
        self.assertEqual(vm.result_message(("feed", "berry"), None, t), "Ha mangiato: mora.")
        self.assertEqual(vm.result_message(("clean",), 2, t), "Pulito (2).")
        self.assertEqual(vm.result_message(("light", "off"), None, t), "Luce spenta.")
        self.assertEqual(vm.result_message(("egg",), None, t), "Un nuovo uovo è pronto.")
        self.assertEqual(vm.result_message(("shower",), "offered", t),
                         "Trascina il soffione sopra di lui.")
        self.assertEqual(vm.result_message(("shower",), "bathed", t), "Doccia fatta, è pulito.")
        self.assertIn("guarito", vm.result_message(("medicine",), True, t))

    def test_album_rows_newest_first_and_mature_wording(self):
        entries = [
            {"form": "mokko", "final_phase": "baby", "born_at": 0, "left_at": 3 * 86400,
             "reason": "neglect"},
            {"form": "kinopon", "final_phase": "farewell_ready", "born_at": 0,
             "left_at": 24 * 86400, "reason": "farewell"},
        ]
        rows = vm.album_rows(entries, self.t)
        self.assertEqual(rows[0][:2], ("kinopon", "Kinopon"))
        self.assertEqual(rows[0][2], "maturo · 24 giorni · ti ha salutato a fine vita")
        self.assertIn("trascurato", rows[1][2])

    def test_duration(self):
        self.assertEqual(vm.duration(self.t, 59), "0 min")
        self.assertEqual(vm.duration(self.t, 3 * 3600 + 120), "3 h 2 min")
        self.assertEqual(vm.duration(self.t, 86400 * 2 + 3600), "2 g 1 h")
        self.assertEqual(vm.duration(self.t, -5), "0 min")


class PanelLaunch(unittest.TestCase):
    def test_panel_env_drops_only_layer_shell_preload(self):
        env = ui_launch.panel_env({"LD_PRELOAD": "libgtk4-layer-shell.so.0 libfoo.so",
                                   "MORIKO_PRELOADED": "1", "X": "y"})
        self.assertEqual(env, {"LD_PRELOAD": "libfoo.so", "X": "y"})
        env = ui_launch.panel_env({"LD_PRELOAD": "libgtk4-layer-shell.so.0"})
        self.assertNotIn("LD_PRELOAD", env)

    def test_missing_gtk_is_a_clear_error(self):
        with mock.patch.dict("sys.modules", {"moriko.ui.panel": None}), \
                mock.patch.dict(os.environ, {}):
            with self.assertRaises(MorikoError) as ctx:
                ui_launch.run_panel({})
        self.assertEqual(ctx.exception.code, "no_gui")

    def test_panel_refuses_to_open_during_tests(self):
        try:
            from moriko.ui import panel
        except (ImportError, ValueError) as exc:
            self.skipTest(f"GTK non disponibile: {exc}")
        with self.assertRaises(RuntimeError):
            panel.run({})

    def test_open_panel_spawns_detached_process(self):
        with mock.patch("subprocess.Popen") as popen:
            ui_launch.open_panel()
        args, kwargs = popen.call_args
        self.assertEqual(args[0][1:], ["-m", "moriko", "panel"])
        self.assertTrue(kwargs["start_new_session"])


class PanelActions(DiskCase):
    """Le azioni dell'app passano dallo stesso App della CLI: qui il giro completo su disco."""

    def test_full_flow_through_app_layer(self):
        t = Texts("it")
        v = vm.build(self.app.status(), t, self.cfg, self.clock.now())
        self.assertEqual(v.kind, "none")
        self.app.egg()
        self.clock.advance(minutes=11)
        v = vm.build(self.app.status(), t, self.cfg, self.clock.now())
        self.assertEqual(v.kind, "living")
        self.clock.advance(hours=4)
        # ogni comando della vista funziona davvero, passando da dispatch come fa l'app
        self.clock.advance(hours=3)
        v = vm.build(self.app.status(), t, self.cfg, self.clock.now())
        feed, clean, play, garden, nap = v.actions
        vm.dispatch(self.app, feed.children[0].command)
        self.assertEqual(self.app.status()["events"][-1]["type"], "ate")
        self.assertEqual(vm.dispatch(self.app, clean.children[1].command), "bathed")  # niente palco
        self.assertTrue(nap.enabled)                       # 7 ore sveglio: energia sotto 80
        self.assertEqual(vm.dispatch(self.app, nap.command), 30)
        self.assertTrue(self.app.status()["napping"])


if __name__ == "__main__":
    unittest.main()


class ViewExport(EngineCase):
    """`moriko view --json`: la stessa vista dell'app, per l'isola Quickshell e simili."""

    def setUp(self):
        super().setUp()
        from moriko.stage import sprites as sprites_mod
        self.sprites = sprites_mod.load(None)
        self.t = Texts("it")

    def export(self, s):
        v = vm.build(self.engine.status(s), self.t, self.cfg, self.clock.now())
        return vm.export(v, self.sprites, self.t)

    def test_living_export_has_commands_icons_and_animation(self):
        s = self.hatch()
        s.needs["satiety"] = 5
        d = self.export(s)
        self.assertEqual((d["kind"], d["title"]), ("living", "Mokko"))
        self.assertTrue(d["animation"]["file"].endswith("mokko/sad.png"))  # affamato = triste
        by_id = {a["id"]: a for a in d["actions"]}
        self.assertIsNone(by_id["feed"]["command"])         # i gruppi si aprono
        self.assertEqual([c["command"] for c in by_id["feed"]["children"]],
                         [["feed", "berry"], ["feed", "acorn"], ["feed", "dew"]])
        self.assertEqual([c["command"] for c in by_id["clean"]["children"]],
                         [["clean"], ["shower"]])          # col palco: soffione da trascinare
        self.assertEqual(by_id["nap"]["command"], ["nap"])
        self.assertFalse(by_id["nap"]["enabled"])           # pieno di energia: non serve
        self.assertTrue(d["alert_icon"]["file"].endswith("icons/feed.png"))
        self.assertEqual(d["alerts"][0], {"id": "hungry", "text": "Ha fame"})
        self.assertEqual(d["open_app"]["command"], ["panel"])
        self.assertEqual(d["mood"], "Giù di morale")
        for a in d["actions"] + [c for a in d["actions"] for c in a["children"]]:
            self.assertTrue(os.path.isfile(a["icon"]["file"]), a)
        for n in d["needs"]:
            self.assertTrue(os.path.isfile(n["icon"]["file"]), n)

    def test_every_command_is_a_real_cli_command(self):
        from moriko.cli import build_parser
        parser = build_parser(self.t)
        s = self.hatch()
        s.sick_since = s.last_tick
        s.poop_seq = 1
        s.poops = [{"id": 1, "x": 0.5, "at": s.last_tick, "awake_minutes": 0, "counted": False}]
        d = self.export(s)
        cmds = [a["command"] for a in d["actions"] if a["command"]] + \
               [c["command"] for a in d["actions"] for c in a["children"]] + \
               [d["open_app"]["command"]]
        for cmd in cmds:
            with self.subTest(cmd):
                self.assertEqual(parser.parse_args(cmd).cmd, cmd[0])

    def test_no_spirit_export(self):
        d = vm.export(vm.build(self.engine.status(None), self.t, self.cfg, 0), self.sprites,
                      self.t)
        self.assertEqual(d["kind"], "none")
        self.assertTrue(d["animation"]["file"].endswith("ghiandino/idle.png"))  # invito: l'uovo
        self.assertEqual(d["actions"][0]["command"], ["egg"])
        self.assertTrue(d["actions"][0]["icon"]["file"].endswith("icons/egg.png"))


class PanelFrame(unittest.TestCase):
    def test_frame_follows_the_compositor(self):
        try:
            from moriko.ui import panel
        except (ImportError, ValueError) as exc:
            self.skipTest(f"GTK non disponibile: {exc}")
        self.assertTrue(panel.compositor_draws_frame({"HYPRLAND_INSTANCE_SIGNATURE": "x"}))
        self.assertFalse(panel.compositor_draws_frame({}))


class Evolution(EngineCase):
    def setUp(self):
        super().setUp()
        self.t = Texts("it")

    def test_news_appears_once_evolved_and_fades(self):
        s = self.hatch()
        s.phase, s.form = "teen", "mokkun"
        self.engine._next_phase(s, self.clock.now())
        st = self.engine.status(s)
        nid, text = vm.news(st, self.t, self.clock.now())
        self.assertTrue(nid)
        self.assertRegex(text, r"^Mokkun è diventato (Hotaruppi|Kinopon|Karepachi)!$")
        v = vm.build(st, self.t, self.cfg, self.clock.now())
        self.assertEqual((v.news_id, v.bubble), (nid, text))
        self.assertEqual(vm.news(st, self.t, self.clock.now() + 16 * 60), (0, ""))

    def test_adult_to_mature_is_not_news(self):
        s = self.hatch()
        s.phase, s.form = "adult", "kinopon"
        self.engine._next_phase(s, self.clock.now())
        self.assertEqual(vm.news(self.engine.status(s), self.t, self.clock.now()), (0, ""))

    def test_garbage_details_are_ignored(self):
        st = {"events": [{"id": 3, "type": "evolved", "at": 0, "detail": "mokkun_unicorno"}]}
        self.assertEqual(vm.news(st, self.t, 10), (0, ""))

    def test_collection_counts_the_whole_lineage(self):
        self.assertEqual(vm.seen_forms([]), set())
        self.assertEqual(vm.seen_forms([], {"form": "ghiandino"}), set())
        self.assertEqual(vm.seen_forms([{"form": "kinopon"}]), {"mokko", "mokkun", "kinopon"})
        self.assertEqual(vm.seen_forms([{"form": "mokko"}], {"form": "mokkun"}),
                         {"mokko", "mokkun"})
        self.assertEqual(vm.seen_forms([{"form": "kirarin"}], {"form": "puru"}),
                         {"koro", "korokko", "kirarin", "puru"})
        rows = vm.collection([{"form": "karepachi"}, {"form": "evil"}, {"form": 3}], None, self.t)
        self.assertEqual([r[0] for r in rows], list(vm.COLLECTION))
        self.assertEqual(len(rows), 15)                          # 3 linee x 5 forme, uova escluse
        self.assertEqual([r[0] for r in rows if r[2]], ["mokko", "mokkun", "karepachi"])
        self.assertEqual(dict((r[0], r[1]) for r in rows)["hotaruppi"], "???")


class NewsExport(EngineCase):
    def test_news_in_json_only_when_recent(self):
        from moriko.stage import sprites as sprites_mod
        t, sprites = Texts("it"), sprites_mod.load(None)
        s = self.hatch()
        d = vm.export(vm.build(self.engine.status(s), t, self.cfg, self.clock.now()), sprites, t)
        self.assertIsNone(d["news"])
        s.phase, s.form = "baby", "mokko"
        self.engine._next_phase(s, self.clock.now())
        d = vm.export(vm.build(self.engine.status(s), t, self.cfg, self.clock.now()), sprites, t)
        self.assertEqual(d["news"]["text"], "Mokko è diventato Mokkun!")
        self.assertGreater(d["news"]["id"], 0)
