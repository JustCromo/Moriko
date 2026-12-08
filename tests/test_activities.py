"""Cibo preferito, buonanotte, orticello, tesoretti e colore dell'app."""

import json

from moriko import config as config_mod
from moriko.config import FOODS
from moriko.errors import MorikoError
from moriko.i18n import Texts
from moriko.state import InvalidState, from_dict
from moriko.ui import settings as st
from moriko.ui import viewmodel as vm

from .helpers import DAY, HOUR, DiskCase, EngineCase, default_cfg, local_ts


def roundtrip(s):
    return from_dict(json.loads(json.dumps(s.to_dict())))


class FavoriteFood(EngineCase):
    def test_each_spirit_has_one_secret_favorite(self):
        s = self.hatch()
        fav = self.engine.favorite_food(s)
        self.assertIn(fav, FOODS)
        self.assertEqual(fav, self.engine.favorite_food(roundtrip(s)))   # sempre lo stesso
        self.assertIsNone(self.engine.status(s)["favorite_food"])         # segreto
        favorites = {self.engine.favorite_food(self.engine.new_egg()) for _ in range(40)}
        self.assertEqual(favorites, set(FOODS))                           # cambia tra spiritelli

    def test_eating_it_makes_it_happier_and_reveals_it(self):
        s = self.hatch()
        fav = self.engine.favorite_food(s)
        other = next(f for f in FOODS if f != fav)
        s.needs.update(satiety=20.0, happiness=40.0)
        self.engine.feed(s, other)
        self.assertNotIn("favorite", [e["type"] for e in s.events])
        s.needs.update(satiety=20.0, happiness=40.0)
        self.engine.feed(s, fav)
        self.assertEqual(s.needs["happiness"],
                         40.0 + self.cfg["food"][fav]["happiness"] + self.cfg["favorite"]["happiness"])
        self.assertIn("favorite", [e["type"] for e in s.events[-2:]])
        self.assertEqual(self.engine.status(s)["favorite_food"], fav)
        self.assertTrue(roundtrip(s).favorite_known)


class Story(EngineCase):
    def at(self, h, mi=0):
        self.clock.set(local_ts(2026, 3, 2, h, mi))

    def test_only_from_sunset_and_once_per_evening(self):
        s = self.hatch()
        with self.assertRaisesCode("not_evening"):
            self.engine.story(s)                 # alle 8 del mattino
        self.at(20)
        self.engine.advance(s)
        s.needs["happiness"] = 50.0
        self.engine.story(s)
        self.assertEqual(s.needs["happiness"], 60.0)
        self.assertTrue(self.engine.status(s)["story_told"])
        with self.assertRaisesCode("story_told"):
            self.engine.story(s)
        self.at(23)                              # già addormentato: la sente lo stesso? no, già letta
        self.engine.advance(s)
        with self.assertRaisesCode("story_told"):
            self.engine.story(s)
        self.clock.set(local_ts(2026, 3, 3, 21))  # la sera dopo
        self.engine.advance(s)
        self.engine.story(s)

    def test_works_while_asleep_at_night_but_not_during_a_nap(self):
        s = self.hatch()
        self.at(23, 30)
        self.engine.advance(s)
        self.assertTrue(s.asleep)
        self.engine.story(s)                     # la ascolta nel dormiveglia

    def test_not_during_a_nap(self):
        self.at(18, 50)
        s2 = self.hatch()
        s2.needs["energy"] = 30.0
        self.engine.nap(s2)
        self.at(19, 10)
        self.engine.advance(s2)
        with self.assertRaisesCode("napping"):
            self.engine.story(s2)


class Garden(EngineCase):
    def test_grows_only_when_watered_and_never_dies(self):
        e = self.engine
        s = self.hatch()
        with self.assertRaisesCode("no_plant"):
            e.water(s)
        e.plant(s)
        with self.assertRaisesCode("already_planted"):
            e.plant(s)
        self.assertTrue(e.status(s)["garden"]["thirsty"])
        for _ in range(5 * 24):                  # senz'acqua aspetta, non cresce né muore
            s.needs.update(satiety=100.0, happiness=100.0, hygiene=100.0, energy=100.0)
            s.poops.clear()
            self.step(s, hours=1)
        self.assertEqual(s.plant_stage, 1)
        stages = []
        for _ in range(4):                       # un'annaffiata al giorno
            if s.plant_stage < 4:
                s.needs.update(satiety=100.0, happiness=100.0, hygiene=100.0, energy=100.0)
                e.water(s)
                with self.assertRaisesCode("not_thirsty"):
                    e.water(s)
            for _ in range(24):
                s.needs.update(satiety=100.0, happiness=100.0, hygiene=100.0, energy=100.0)
                s.poops.clear()
                self.step(s, hours=1)
            stages.append(s.plant_stage)
        self.assertEqual(stages, [2, 3, 4, 4])
        self.assertIn("bloomed", [ev["type"] for ev in s.events])
        with self.assertRaisesCode("plant_bloomed"):
            e.water(s)

    def test_harvest_gives_a_flower_treasure_and_frees_the_garden(self):
        e = self.engine
        s = self.hatch()
        with self.assertRaisesCode("not_bloomed"):
            e.harvest(s)
        s.plant_stage = 4
        s.needs["happiness"] = 50.0
        e.harvest(s)
        self.assertEqual((s.plant_stage, s.found), (0, ["flower"]))
        self.assertEqual(s.needs["happiness"], 65.0)
        e.plant(s)                               # si può ricominciare

    def test_vacation_pauses_the_garden(self):
        e = self.engine
        s = self.hatch()
        e.plant(s)
        e.water(s)
        e.vacation(s, True)
        self.step(s, days=10)
        e.vacation(s, False)
        self.assertEqual(s.plant_stage, 1)
        self.assertFalse(e.status(s)["garden"]["thirsty"])   # l'acqua c'è ancora

    def test_tampered_garden_is_rejected(self):
        raw = self.hatch().to_dict()
        for bad in ({"plant_stage": 5}, {"plant_stage": -1}, {"plant_stage": True},
                    {"plant_growth": -3}, {"watered_until": "domani"},
                    {"found": ["gold"]}, {"found": ["pebble"] * 6}, {"found": "pebble"},
                    {"favorite_known": "yes"}):
            with self.assertRaises(InvalidState, msg=bad):
                from_dict(dict(raw, **bad))
        old = {k: v for k, v in raw.items() if k not in (
            "plant_stage", "plant_growth", "watered_until", "found", "favorite_known",
            "last_story_at")}
        s = from_dict(old)                       # stati salvati prima dell'orto
        self.assertEqual((s.plant_stage, s.found, s.favorite_known), (0, [], False))


class Treasures(EngineCase):
    def test_finds_about_one_a_day_and_never_while_asleep_or_sick(self):
        e = self.engine
        s = self.hatch()
        s.rng_seed = "5eed5eed5eed5eed"                # il caso dipende dal seme: test ripetibile
        found, hours = [], 0
        for _ in range(20 * 24):
            s.needs.update(satiety=90.0, happiness=90.0, hygiene=90.0, energy=90.0, health=100.0)
            s.poops.clear()
            s.sick_since = None                  # da malato non cerca: qui resta sano
            last = s.event_seq
            self.step(s, hours=1)
            hours += 1
            for ev in s.events:                  # trovato mentre era sveglio (di giorno)
                if ev["type"] == "found" and ev["id"] > last:
                    self.assertFalse(e.is_night(ev["at"]))
            found += s.found
            s.found = []
            if s.phase not in ("baby", "teen"):
                break
        days = hours / 24
        self.assertTrue(0.4 * days <= len(found) <= 2.5 * days, (len(found), days))
        self.assertTrue(set(found) <= set(config_mod.TREASURES))

    def test_none_when_switched_off_and_capped(self):
        cfg = default_cfg(treasures={"per_day": 24})
        from moriko.engine import Engine
        e = Engine(cfg, self.clock)
        s = e.new_egg()
        self.clock.advance(minutes=11)
        e.advance(s)
        self.clock.advance(hours=8)
        e.advance(s)
        self.assertEqual(len(s.found), 5)        # mai più di 5 in attesa
        roundtrip(s)


class TreasuresOnDisk(DiskCase):
    def test_found_treasures_move_to_the_collection_that_outlives_the_spirit(self):
        self.hatch_on_disk()
        self.app.run(lambda e, s: (s, s.found.extend(["feather", "pebble", "feather"])))
        self.assertEqual(self.app.treasures()["feather"], 2)
        raw = json.loads(self.store.state_path.read_text())
        self.assertEqual(raw["found"], [])

    def test_bad_collection_file_is_set_aside(self):
        self.hatch_on_disk()
        for bad in ('{"version": 1, "counts": {"gold": 1}}', "nope",
                    '{"version": 1, "counts": {"pebble": -1}}'):
            self.store.treasures_path.write_text(bad)
            self.assertEqual(sum(self.app.treasures().values()), 0)

    def test_backup_keeps_treasures(self):
        self.hatch_on_disk()
        self.app.run(lambda e, s: (s, s.found.append("crystal")))
        path = self.root / "copia.json"
        self.app.backup(path)
        self.store.treasures_path.unlink()
        self.app.restore(path, replace=True)
        self.assertEqual(self.app.treasures()["crystal"], 1)


class AppView(EngineCase):
    def view(self, s, lang="it"):
        return vm.build(self.engine.status(s), Texts(lang), self.cfg, self.clock.now())

    def test_garden_button_offers_only_what_makes_sense(self):
        s = self.hatch()
        g = {a.id: a for a in self.view(s).actions}["garden"]
        self.assertEqual([c.command for c in g.children], [("garden", "plant")])
        self.engine.plant(s)
        g = {a.id: a for a in self.view(s).actions}["garden"]
        self.assertEqual([c.command for c in g.children], [("garden", "water")])
        self.assertTrue(g.highlight)             # ha sete
        s.plant_stage = 4
        g = {a.id: a for a in self.view(s).actions}["garden"]
        self.assertEqual([c.command for c in g.children], [("garden", "harvest")])

    def test_story_button_only_in_the_evening(self):
        s = self.hatch()
        self.assertNotIn("story", [a.id for a in self.view(s).actions])
        self.clock.set(local_ts(2026, 3, 2, 20))
        self.engine.advance(s)
        self.assertIn("story", [a.id for a in self.view(s).actions])
        self.engine.story(s)
        story = {a.id: a for a in self.view(s).actions}["story"]
        self.assertFalse(story.enabled)

    def test_favorite_has_a_heart_once_discovered_and_bubble_says_so(self):
        s = self.hatch()
        fav = self.engine.favorite_food(s)
        s.needs["satiety"] = 10.0
        self.engine.feed(s, fav)
        v = self.view(s)
        foods = {a.id: a for a in v.actions}["feed"].children
        self.assertTrue(any(c.label.endswith("♥") for c in foods))
        self.assertEqual(v.bubble, Texts("it")("bubble.favorite"))

    def test_treasure_bubble(self):
        s = self.hatch()
        s.events.append({"id": 999, "type": "found", "at": self.clock.now(), "detail": "clover"})
        s.event_seq = 999
        self.assertIn("🍀", self.view(s, "en").bubble)


class Accent(EngineCase):
    def test_accent_setting(self):
        for a in config_mod.ACCENTS:
            default_cfg(app={"accent": a})
        with self.assertRaises(MorikoError):
            default_cfg(app={"accent": "neon"})
        opts = st.choices("app.accent", "mint", Texts("fr"))
        self.assertEqual([v for v, _ in opts], list(config_mod.ACCENTS))
        self.assertTrue(st.needs_rebuild("app.accent"))
