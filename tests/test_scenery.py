"""Calendario del bosco, paesaggi dell'app, orticello e farfalla sul palco."""

import json
import random
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from moriko import seasons
from moriko.errors import MorikoError
from moriko.i18n import Texts
from moriko.stage import sprites as sprites_mod
from moriko.stage.actor import (BUTTERFLY_LIFE, PLANT_AT, WATERING, Actor)
from moriko.ui import viewmodel as vm

from .helpers import EngineCase, default_cfg
from .test_stage import REAL, ev, needs, status


class Calendar(unittest.TestCase):
    def test_seasons_take_turns_every_few_days(self):
        start = date(2027, 3, 1)
        names = [seasons.season_at(start + timedelta(days=i), 7)[0] for i in range(56)]
        runs = [names[0]]
        for n in names[1:]:
            if n != runs[-1]:
                runs.append(n)
        self.assertLessEqual(set(runs), set(seasons.SEASONS))
        for a, b in zip(runs, runs[1:]):                 # sempre nello stesso ordine
            self.assertEqual(seasons.SEASONS[(seasons.SEASONS.index(a) + 1) % 4], b)
        for i in range(0, 56 - 7):                        # ogni stagione dura 7 giorni
            day = start + timedelta(days=i)
            name, left = seasons.season_at(day, 7)
            self.assertTrue(1 <= left <= 7)
            self.assertEqual(seasons.season_at(day + timedelta(days=left - 1), 7)[0], name)
            self.assertNotEqual(seasons.season_at(day + timedelta(days=left), 7)[0], name)

    def test_any_length_and_absurd_values(self):
        d = date(2027, 6, 15)
        self.assertEqual(seasons.season_at(d, 1)[1], 1)
        self.assertEqual(seasons.season_at(d, 0), seasons.season_at(d, 1))   # mai diviso zero
        self.assertIn(seasons.season_at(date(1990, 1, 1), 30)[0], seasons.SEASONS)  # prima dell'inizio
        default_cfg(seasons={"days": 30})
        for bad in (0, -3, 400, 2.5, "7", True):
            with self.assertRaises(MorikoError, msg=bad):
                default_cfg(seasons={"days": bad})

    def test_status_and_view_show_the_season(self):
        case = EngineCase("run")
        case.setUp()
        s = case.hatch()
        st = case.engine.status(s)
        self.assertIn(st["season"]["name"], seasons.SEASONS)
        v = vm.build(st, Texts("it"), case.cfg, case.clock.now())
        self.assertEqual(v.season, st["season"]["name"])
        self.assertEqual(v.line, "muschio")
        self.assertIn("Stagione", [k for k, _ in v.details])


class SeasonBubble(EngineCase):
    def test_first_day_of_a_new_season_says_so(self):
        s = self.hatch()
        s.needs.update(satiety=90.0, happiness=90.0, hygiene=90.0, energy=90.0)
        t = Texts("it")
        st = self.engine.status(s)
        st["season"] = {"name": "winter", "days_left": self.cfg["seasons"]["days"]}
        st["alerts"] = []
        self.assertEqual(vm.build(st, t, self.cfg, self.clock.now()).bubble,
                         t("bubble.season_winter"))
        st["season"]["days_left"] = 3                     # dal secondo giorno, niente annuncio
        self.assertNotEqual(vm.build(st, t, self.cfg, self.clock.now()).bubble,
                            t("bubble.season_winter"))
        st["season"]["days_left"] = self.cfg["seasons"]["days"]
        st["alerts"] = ["hungry"]                         # gli avvisi vengono prima
        self.assertEqual(vm.build(st, t, self.cfg, self.clock.now()).bubble,
                         t("bubble.alert_hungry"))

    def test_garden_and_watering_in_the_view(self):
        s = self.hatch()
        self.engine.plant(s)
        v = vm.build(self.engine.status(s), Texts("en"), self.cfg, self.clock.now())
        self.assertEqual((v.plant, v.thirsty, v.watering), (1, True, False))
        self.engine.water(s)
        now = self.clock.now()
        v = vm.build(self.engine.status(s), Texts("en"), self.cfg, now)
        self.assertEqual((v.plant, v.thirsty, v.watering), (1, False, True))
        v = vm.build(self.engine.status(s), Texts("en"), self.cfg, now + 30)
        self.assertFalse(v.watering)


def raw_sprites() -> dict:
    return json.loads((REAL / "sprites.json").read_text())


class Landscapes(unittest.TestCase):
    def test_one_landscape_per_line_all_seasons_and_moments(self):
        sp = sprites_mod.load(REAL)
        self.assertEqual(set(sp.backgrounds), {"muschio", "ruscello", "roccia"})
        self.assertEqual((sp.bg_size, sp.ground_y), ((75, 100), 88))
        for line in sp.backgrounds:
            for season in seasons.SEASONS:
                for moment in ("day", "dusk", "night"):
                    self.assertTrue(sp.background(line, season, moment).is_file())
        self.assertEqual(sp.background("sconosciuta", "summer", "day"),
                         sp.background("muschio", "summer", "day"))

    def test_sprite_sets_without_landscapes_still_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sprites"
            shutil.copytree(REAL, root)
            meta = raw_sprites()
            meta.pop("backgrounds")
            (root / "sprites.json").write_text(json.dumps(meta))
            sp = sprites_mod.load(root)
            self.assertEqual(sp.backgrounds, {})
            self.assertIsNone(sp.background("muschio", "spring", "day"))

    def test_tampered_landscapes_are_refused(self):
        def bad(change):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "sprites"
                shutil.copytree(REAL, root)
                meta = raw_sprites()
                change(meta, root)
                (root / "sprites.json").write_text(json.dumps(meta))
                with self.assertRaises(sprites_mod.SpriteError):
                    sprites_mod.load(root)
        land = lambda m: m["backgrounds"]["landscapes"]["bosco"]  # noqa: E731
        bad(lambda m, r: m.update(backgrounds=[]))
        bad(lambda m, r: m["backgrounds"].update(ground_y=200))
        bad(lambda m, r: m["backgrounds"].update(ground_y=True))
        bad(lambda m, r: m["backgrounds"].update(size=[75]))
        bad(lambda m, r: m["backgrounds"].update(landscapes={}))
        bad(lambda m, r: land(m).update(line="vulcano"))
        bad(lambda m, r: land(m).update(line="ruscello"))           # due paesaggi per una linea
        bad(lambda m, r: land(m)["seasons"].pop("winter"))
        bad(lambda m, r: land(m)["seasons"]["spring"].pop("dusk"))
        bad(lambda m, r: land(m)["seasons"]["spring"].update(day="../../etc/passwd"))
        bad(lambda m, r: land(m)["seasons"]["spring"].update(day="/etc/hostname"))
        bad(lambda m, r: land(m)["seasons"]["spring"].update(day="backgrounds/manca.png"))
        # un'immagine della misura sbagliata
        bad(lambda m, r: land(m)["seasons"]["spring"].update(day="objects/heart.png"))
        # un file che non è un PNG
        def fake(m, r):
            (r / "backgrounds" / "bosco_spring_day.png").write_bytes(b"GIF89a" + b"\0" * 40)
        bad(fake)


class StageGarden(unittest.TestCase):
    def setUp(self):
        self.sp = sprites_mod.load(REAL)
        self.actor = Actor(self.sp, scale=3, rng=random.Random(1))
        self.actor.resize(1920)
        self.now = 1000.0

    def objs(self):
        return {sp.anim_key[1]: sp for sp in self.actor.scene(self.now).sprites
                if sp.anim_key[0] == "obj"}

    def test_plant_stands_in_its_corner_and_shows_thirst(self):
        a = self.actor
        a.sync(dict(status(), garden={"stage": 2, "thirsty": True}), self.now)
        o = self.objs()
        self.assertIn("plant_2", o)
        self.assertIn("plant_thirsty", o)
        plant = self.sp.objects["plant_2"]
        self.assertAlmostEqual(o["plant_2"].x + plant.width * 3 / 2, a.poop_x(PLANT_AT), delta=3)
        a.sync(dict(status(), garden={"stage": 4, "thirsty": False}), self.now)
        o = self.objs()
        self.assertIn("plant_4", o)
        self.assertNotIn("plant_thirsty", o)
        a.sync(dict(status(), garden={"stage": 0, "thirsty": False}), self.now)
        self.assertFalse([k for k in self.objs() if k.startswith("plant")])
        a.sync(dict(status(phase="egg", form="ghiandino"), garden={"stage": 3}), self.now)
        self.assertFalse([k for k in self.objs() if k.startswith("plant")])

    def test_watering_can_book_and_treasure(self):
        a = self.actor
        g = {"stage": 2, "thirsty": False}
        a.sync(dict(status(), garden=g), self.now)
        a.sync(dict(status(events=[ev(1, "watered")]), garden=g), self.now)
        self.assertIn("watering_can", self.objs())
        self.now += WATERING + 0.1
        a.tick(self.now)
        self.assertNotIn("watering_can", self.objs())
        a.sync(dict(status(events=[ev(1, "watered"), ev(2, "story")]), garden=g), self.now)
        self.assertIn("book", self.objs())
        self.now += 5
        a.tick(self.now)
        a.sync(dict(status(events=[ev(3, "found", "crystal")]), garden=g), self.now)
        self.assertIn("treasure_crystal", self.objs())
        self.now += 5
        a.tick(self.now)
        a.sync(dict(status(events=[ev(4, "found", "../../x")]), garden=g), self.now)
        self.assertIn("heart", self.objs())                # tesoretto sconosciuto: un cuore


class StageButterfly(unittest.TestCase):
    def setUp(self):
        self.actor = Actor(sprites_mod.load(REAL), scale=3, rng=random.Random(1),
                           butterfly_rng=random.Random(2))
        self.actor.resize(1920)
        self.now = 1000.0
        self.actor.sync(dict(status(), needs=needs()), self.now)

    def run_for(self, seconds, dt=0.05):
        end = self.now + seconds
        while self.now < end:
            self.now += dt
            self.actor.tick(self.now)

    def test_a_butterfly_comes_and_he_catches_it(self):
        a = self.actor
        a.tick(self.now)
        a.next_butterfly = self.now + 1
        self.run_for(1.2)
        self.assertIsNotNone(a.butterfly)
        start = a.x
        caught = False
        for _ in range(int(BUTTERFLY_LIFE / 0.05)):
            self.run_for(0.05)
            if a.butterfly is not None and a.butterfly.leaving:
                caught = a.current()[1] == "happy"
                break
        self.assertTrue(caught)
        self.assertNotEqual(a.x, start)                   # si è mosso per rincorrerla
        names = [sp.anim_key[1] for sp in a.scene(self.now).sprites]
        self.assertIn("butterfly", names)
        self.run_for(8)
        self.assertIsNone(a.butterfly)                    # volata via
        self.assertGreater(a.next_butterfly, self.now)

    def test_no_butterflies_while_asleep_hidden_or_playing(self):
        a = self.actor
        a.sync(dict(status(animation="sleep"), needs=needs(), asleep=True), self.now)
        a.next_butterfly = self.now
        self.run_for(3)
        self.assertIsNone(a.butterfly)
        a.sync(dict(status(), needs=needs()), self.now)
        a.hidden = True
        self.run_for(3)
        self.assertIsNone(a.butterfly)
        a.hidden = False
        self.run_for(0.2)
        self.assertIsNotNone(a.butterfly)
        a.sync(dict(status(animation="sleep"), needs=needs()), self.now)   # si addormenta
        self.run_for(0.5)
        self.assertTrue(a.butterfly is None or a.butterfly.leaving)

    def test_old_sprite_sets_have_no_butterfly(self):
        a = self.actor
        objs = dict(a.sprites.objects)
        objs.pop("butterfly")
        a.sprites = sprites_mod.SpriteSet(**{**a.sprites.__dict__, "objects": objs})
        a.next_butterfly = self.now
        self.run_for(3)
        self.assertIsNone(a.butterfly)
