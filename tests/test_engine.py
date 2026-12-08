import time
import unittest

from moriko.lines import LINES
from moriko.engine import Engine
from moriko.clock import FakeClock
from moriko.state import NEEDS, from_dict

from .helpers import DAY, HOUR, ROME, START, EngineCase, default_cfg, local_ts


class EggAndPhases(EngineCase):
    def test_egg_hatches_after_configured_minutes(self):
        s = self.engine.new_egg()
        self.step(s, minutes=7)
        self.assertEqual(s.phase, "egg")
        self.assertEqual(self.engine.animation(s), "idle")
        self.step(s, minutes=2)
        self.assertEqual(self.engine.animation(s), "wobble")
        self.step(s, minutes=2)
        self.assertEqual(s.phase, "baby")
        self.assertEqual(s.form, LINES[s.line].baby)            # il cucciolo della sua linea
        self.assertIn("hatched", [e["type"] for e in s.events])

    def test_egg_needs_do_not_change(self):
        s = self.engine.new_egg()
        self.step(s, minutes=5)
        self.assertEqual(s.needs, {k: 100.0 for k in NEEDS})

    def test_good_care_full_life_becomes_hotaruppi_and_waits_for_goodbye(self):
        # qui conta il percorso delle cure: estrazione resa certa (great->Hotaruppi, ...)
        self.cfg["evolution"] = {"great": {"great": 1, "normal": 0, "neglected": 0},
                                 "good": {"great": 0, "normal": 1, "neglected": 0},
                                 "poor": {"great": 0, "normal": 0, "neglected": 1}}
        s = self.hatch()
        self.live(s, 2 * 24 + 1, self.good_care)
        self.assertEqual(s.phase, "teen")
        self.live(s, 5 * 24, self.good_care)
        self.assertEqual((s.phase, s.form), ("adult", "hotaruppi"))
        self.assertLessEqual(s.care_mistakes, 3)
        self.live(s, 10 * 24, self.good_care)
        self.assertEqual(s.phase, "mature")
        self.live(s, 7 * 24, self.good_care)
        self.assertEqual(s.phase, "farewell_ready")
        frozen = dict(s.needs)
        self.step(s, days=60)  # aspetta il saluto per sempre, senza bisogni
        self.assertEqual(s.phase, "farewell_ready")
        self.assertEqual(s.needs, frozen)
        self.assertEqual(self.engine.alerts(s), ["goodbye"])
        self.assertEqual(self.engine.animation(s), "wave" if not s.asleep else "sleep")
        self.engine.goodbye(s)
        self.assertEqual((s.phase, s.leave_reason, s.final_phase),
                         ("gone", "farewell", "farewell_ready"))

    def test_total_life_is_about_24_days(self):
        s = self.hatch()
        self.live(s, 24 * 24 + 1, self.good_care)
        self.assertEqual(s.phase, "farewell_ready")
        age_days = (s.phase_started_at - s.born_at) / DAY
        self.assertAlmostEqual(age_days, 24, delta=0.1)

    def test_adult_grade_is_a_weighted_draw(self):
        import random
        from collections import Counter
        e = self.engine
        self.assertEqual((e.care_level(0), e.care_level(3), e.care_level(4), e.care_level(9),
                          e.care_level(10)), ("great", "great", "good", "good", "poor"))
        for mistakes, likely in ((0, "great"), (5, "normal"), (20, "neglected")):
            rng = random.Random(7)
            c = Counter(e.adult_grade(mistakes, rng) for _ in range(3000))
            self.assertEqual(c.most_common(1)[0][0], likely)
            self.assertEqual(set(c), {"great", "normal", "neglected"})  # sorprese possibili

    def test_zero_weight_never_drawn_and_seeded_draw_is_repeatable(self):
        import random
        self.cfg["evolution"]["great"] = {"great": 0, "normal": 1, "neglected": 0}
        self.assertEqual({self.engine.adult_grade(0, random.Random(i)) for i in range(50)},
                         {"normal"})
        s1, s2 = self.hatch(), self.hatch()
        s2.rng_seed = s1.rng_seed
        s2.rng_counter = s1.rng_counter
        self.assertEqual(self.engine.adult_grade(5, self.engine._rand(s1)),
                         self.engine.adult_grade(5, self.engine._rand(s2)))

    def test_sloppy_care_becomes_kinopon_or_karepachi(self):
        # qui conta il percorso delle cure: estrazione resa certa (great->Hotaruppi, ...)
        self.cfg["evolution"] = {"great": {"great": 1, "normal": 0, "neglected": 0},
                                 "good": {"great": 0, "normal": 1, "neglected": 0},
                                 "poor": {"great": 0, "normal": 0, "neglected": 1}}
        def sloppy(s):  # controlla solo ogni 12 ore
            hour = self.clock.local(self.clock.now()).hour
            if hour not in (9, 21):
                return
            if s.poops:
                self.engine.clean(s)
            while s.sick_since is not None:
                self.engine.medicine(s)
            if not s.asleep:
                if s.needs["satiety"] < 90:
                    self.engine.feed(s, "berry")
                    if s.needs["satiety"] < 90:
                        self.engine.feed(s, "berry")
                self.engine.bathe(s)
                for _ in range(3):
                    self.clock.advance(seconds=31)
                    self.engine.pet(s)
        s = self.hatch()
        self.live(s, 7 * 24 + 1, sloppy)
        self.assertEqual(s.phase, "adult")
        self.assertIn(s.form, ("kinopon", "karepachi"))
        self.assertGreater(s.care_mistakes, 3)

    def test_care_mistakes_not_counted_after_mokkun(self):
        s = self.hatch()
        self.live(s, 7 * 24 + 1, self.good_care)
        before = s.care_mistakes
        s.needs["satiety"] = 0
        self.live(s, 3)  # nessuna cura per qualche ora da adulto
        self.assertEqual(s.care_mistakes, before)


class Needs(EngineCase):
    def test_needs_decay_per_hour_awake(self):
        s = self.hatch()
        sat, hap, hyg, en = (s.needs[k] for k in ("satiety", "happiness", "hygiene", "energy"))
        self.step(s, hours=2)
        self.assertAlmostEqual(s.needs["satiety"], sat - 10, delta=0.2)
        self.assertAlmostEqual(s.needs["happiness"], hap - 8, delta=0.2)
        self.assertAlmostEqual(s.needs["hygiene"], hyg - 4, delta=0.2)
        self.assertAlmostEqual(s.needs["energy"], en - 8, delta=0.2)

    def test_sleeps_at_night_and_wakes_with_light_on(self):
        s = self.hatch()  # 8:11
        self.clock.set(local_ts(2026, 3, 2, 22, 40))
        self.engine.advance(s)
        self.assertTrue(s.asleep)
        self.assertEqual(self.engine.mood(s), "asleep")
        self.assertIn("light", self.engine.alerts(s))
        self.engine.set_light(s, False)
        self.clock.set(local_ts(2026, 3, 3, 7, 40))
        self.engine.advance(s)
        self.assertFalse(s.asleep)
        self.assertTrue(s.light_on)
        types = [e["type"] for e in s.events]
        self.assertIn("fell_asleep", types)
        self.assertIn("woke_up", types)

    def test_sleep_slows_hunger_and_restores_energy(self):
        s = self.hatch()
        self.clock.set(local_ts(2026, 3, 2, 22, 31))
        self.engine.advance(s)
        s.needs["energy"] = 20
        s.needs["satiety"] = 100
        sat = s.needs["satiety"]
        self.engine.set_light(s, False)
        self.step(s, hours=8)
        self.assertAlmostEqual(s.needs["satiety"], sat - 5 * 0.33 * 8, delta=0.5)
        self.assertGreaterEqual(s.needs["energy"], 100)

    def test_light_on_sleep_is_less_restful(self):
        dark, lit = self.hatch(), None
        self.clock.set(local_ts(2026, 3, 2, 22, 31))
        self.engine.advance(dark)
        import copy
        lit = copy.deepcopy(dark)
        dark.needs["energy"] = lit.needs["energy"] = 10
        self.engine.set_light(dark, False)
        self.step(dark, hours=4)
        self.engine.advance(lit)
        self.assertGreater(dark.needs["energy"], lit.needs["energy"] + 20)

    def test_sleep_window_follows_local_time_across_dst(self):
        # 29 marzo 2026: in Italia l'ora passa da 2:00 a 3:00.
        clock = FakeClock(local_ts(2026, 3, 28, 12), tz=ROME)
        e = Engine(self.cfg, clock)
        self.assertTrue(e.is_night(local_ts(2026, 3, 29, 22, 31)))
        self.assertFalse(e.is_night(local_ts(2026, 3, 29, 22, 29)))
        self.assertTrue(e.is_night(local_ts(2026, 3, 29, 7, 29)))
        self.assertFalse(e.is_night(local_ts(2026, 3, 29, 7, 30)))

    def test_feed_raises_satiety_and_weight_and_refuses_when_full(self):
        s = self.hatch()
        s.needs["satiety"] = 40
        self.engine.feed(s, "berry")
        self.assertEqual(s.needs["satiety"], 65)
        self.engine.feed(s, "acorn")
        self.assertEqual(s.needs["satiety"], 75)
        self.assertEqual(s.weight, 5 + 1 + 2)
        self.engine.feed(s, "dew")
        self.engine.feed(s, "dew")
        self.assertEqual(s.needs["satiety"], 95)
        with self.assertRaisesCode("full"):
            self.engine.feed(s, "berry")
        self.assertEqual(s.events[-1]["type"], "refused")

    def test_unknown_food_is_usage_error(self):
        s = self.hatch()
        with self.assertRaisesCode("usage"):
            self.engine.feed(s, "pizza")

    def test_actions_refused_while_asleep_except_clean_medicine_light(self):
        s = self.hatch()
        self.clock.set(local_ts(2026, 3, 2, 23, 0))
        self.engine.advance(s)
        for action in (lambda: self.engine.feed(s, "berry"), lambda: self.engine.pet(s),
                       lambda: self.engine.bathe(s)):
            with self.assertRaisesCode("asleep"):
                action()
        self.engine.set_light(s, False)
        with self.assertRaisesCode("nothing_to_clean"):
            self.engine.clean(s)
        with self.assertRaisesCode("not_sick"):
            self.engine.medicine(s)

    def test_actions_refused_on_egg_and_without_spirit(self):
        s = self.engine.new_egg()
        with self.assertRaisesCode("is_egg"):
            self.engine.feed(s, "berry")
        with self.assertRaisesCode("no_spirit"):
            self.engine.feed(None, "berry")

    def test_bathe_restores_hygiene(self):
        s = self.hatch()
        s.needs["hygiene"] = 12
        self.engine.bathe(s)
        self.assertEqual(s.needs["hygiene"], 100)


class Pet(EngineCase):
    def test_pet_cooldown_and_spam_anger(self):
        s = self.hatch()
        s.needs["happiness"] = 50
        self.assertEqual(self.engine.pet(s), "happy")
        self.assertEqual(s.needs["happiness"], 55)
        self.clock.advance(seconds=2)
        self.assertEqual(self.engine.pet(s), "calm")
        self.assertEqual(s.needs["happiness"], 55)
        reactions = []
        self.engine.pet(s, click=True)
        for _ in range(5):
            self.clock.advance(seconds=1)
            reactions.append(self.engine.pet(s, click=True))
        self.assertEqual(reactions[-1], "angry")
        self.assertEqual(s.needs["happiness"], 50)
        self.assertEqual(s.events[-1]["type"], "angry")

    def test_slow_clicks_never_angry(self):
        s = self.hatch()
        for _ in range(20):
            self.clock.advance(seconds=3)
            self.assertNotEqual(self.engine.pet(s, click=True), "angry")

    def test_mouse_strokes_never_angry(self):
        s = self.hatch()
        for _ in range(50):
            self.clock.advance(seconds=0.5)
            self.assertNotEqual(self.engine.pet(s), "angry")

    def test_hotaruppi_glows_at_dusk_only(self):
        s = self.hatch()
        s.phase, s.form = "adult", "hotaruppi"
        self.clock.set(local_ts(2026, 3, 2, 15, 0))
        self.assertEqual(self.engine.animation(s), "idle")
        self.clock.set(local_ts(2026, 3, 2, 20, 0))
        self.assertEqual(self.engine.animation(s), "glow")
        s.form = "kinopon"
        self.assertEqual(self.engine.animation(s), "idle")


class Poop(EngineCase):
    def test_poop_arrives_2_to_4_hours_after_meal(self):
        s = self.hatch()
        s.needs["satiety"] = 50
        self.engine.feed(s, "berry")
        self.step(s, hours=1.9)
        self.assertEqual(s.poops, [])
        self.step(s, hours=2.2)
        self.assertEqual(len(s.poops), 1)
        self.assertTrue(0.1 <= s.poops[0]["x"] <= 0.9)

    def test_no_poop_while_asleep_it_waits_for_morning(self):
        s = self.hatch()
        self.clock.set(local_ts(2026, 3, 2, 22, 0))
        self.engine.advance(s)
        s.needs["satiety"] = 50
        self.engine.feed(s, "berry")
        self.clock.set(local_ts(2026, 3, 3, 7, 0))
        self.engine.advance(s)
        self.assertEqual(s.poops, [])
        self.clock.set(local_ts(2026, 3, 3, 7, 35))
        self.engine.advance(s)
        self.assertEqual(len(s.poops), 1)

    def test_poops_capped_and_clean(self):
        s = self.hatch()
        for _ in range(8):  # di giorno, una cacca ogni pochi minuti
            s.next_poop_at = s.last_tick
            self.step(s, minutes=2)
        self.assertEqual(len(s.poops), self.cfg["poop"]["max"])
        first = s.poops[0]["id"]
        self.assertEqual(self.engine.clean(s, first), 1)
        with self.assertRaisesCode("no_such_poop"):
            self.engine.clean(s, first)
        self.assertEqual(self.engine.clean(s), 3)
        with self.assertRaisesCode("nothing_to_clean"):
            self.engine.clean(s)

    def test_poops_make_hygiene_drop_faster(self):
        s = self.hatch()
        s.poops = [{"id": 1, "x": 0.5, "at": s.last_tick, "awake_minutes": 0.0,
                    "counted": False}]
        s.poop_seq = 1
        before = s.needs["hygiene"]
        self.step(s, hours=2)
        self.assertAlmostEqual(before - s.needs["hygiene"], (2 + 5) * 2, delta=0.3)

    def test_poop_left_three_awake_hours_is_one_mistake(self):
        s = self.hatch()
        s.poops = [{"id": 1, "x": 0.5, "at": s.last_tick, "awake_minutes": 0.0,
                    "counted": False}]
        s.poop_seq = 1
        self.step(s, hours=2.9)
        self.assertEqual(s.care_mistakes, 0)
        self.step(s, hours=5)
        self.assertEqual(s.care_mistakes, 1)  # una sola volta per cacca


class Sickness(EngineCase):
    def test_low_health_makes_sick_and_medicine_cures(self):
        s = self.hatch()
        s.needs["health"] = 30.5
        s.needs["satiety"] = 5
        self.step(s, hours=1)
        self.assertIsNotNone(s.sick_since)
        self.assertEqual(self.engine.mood(s), "sick")
        self.assertIn("sick", self.engine.alerts(s))
        self.assertTrue(self.engine.medicine(s))
        self.assertIsNone(s.sick_since)

    def test_very_low_health_needs_two_doses(self):
        s = self.hatch()
        s.needs["health"] = 5
        s.sick_since = s.last_tick
        self.assertFalse(self.engine.medicine(s))
        self.assertTrue(self.engine.medicine(s))

    def test_sick_untreated_for_24h_leaves(self):
        s = self.hatch()
        s.needs["health"] = 29
        s.needs["satiety"] = 100
        self.step(s, minutes=2)
        self.assertIsNotNone(s.sick_since)
        self.live(s, 23)
        self.assertNotEqual(s.phase, "gone")
        self.live(s, 1.1)
        self.assertEqual((s.phase, s.leave_reason), ("gone", "illness"))

    def test_untreated_sickness_counts_one_mistake_after_6h(self):
        s = self.hatch()
        s.sick_since = s.last_tick
        s.needs["health"] = 25
        s.needs.update(satiety=100, happiness=100, hygiene=100, energy=100)
        self.step(s, hours=5.9)
        self.assertEqual(s.care_mistakes, 0)
        self.step(s, hours=1)
        self.assertEqual(s.care_mistakes, 1)


class Leaving(EngineCase):
    def _well_fed_at(self, when: float):
        s = self.hatch()
        while self.clock.now() < when - 3600:
            self.live(s, 1, self.good_care)
        self.clock.set(when)
        self.engine.advance(s)
        s.needs.update(satiety=100, happiness=100, hygiene=100, energy=100, health=100)
        return s

    def test_weekend_away_makes_it_leave(self):
        s = self._well_fed_at(local_ts(2026, 3, 6, 18, 0))  # venerdì 18:00
        self.clock.set(local_ts(2026, 3, 9, 9, 0))           # lunedì 9:00
        self.engine.advance(s)
        self.assertEqual(s.phase, "gone")
        self.assertIn(s.leave_reason, ("neglect", "illness"))
        left = self.clock.local(s.left_at)
        self.assertEqual(left.weekday(), 6)  # se n'è andato di domenica

    def test_one_night_away_is_fine(self):
        s = self._well_fed_at(local_ts(2026, 3, 3, 20, 0))
        self.clock.set(local_ts(2026, 3, 4, 9, 0))
        self.engine.advance(s)
        self.assertEqual(s.phase, "teen")
        self.assertIsNone(s.sick_since)

    def test_a_long_day_away_is_survived(self):
        s = self._well_fed_at(local_ts(2026, 3, 3, 8, 0))
        self.clock.set(local_ts(2026, 3, 4, 23, 0))  # 39 ore dopo
        self.engine.advance(s)
        self.assertNotEqual(s.phase, "gone")

    def test_goodbye_only_when_ready(self):
        s = self.hatch()
        with self.assertRaisesCode("not_ready_goodbye"):
            self.engine.goodbye(s)
        with self.assertRaisesCode("no_spirit"):
            self.engine.goodbye(None)

    def test_farewell_ready_refuses_care_actions(self):
        s = self.hatch()
        s.phase, s.form = "farewell_ready", "kinopon"
        for action in (lambda: self.engine.feed(s, "berry"), lambda: self.engine.pet(s),
                       lambda: self.engine.medicine(s), lambda: self.engine.clean(s)):
            with self.assertRaisesCode("waiting_goodbye"):
                action()

    def test_gone_refuses_everything_and_allows_new_egg(self):
        s = self._well_fed_at(START + 3600)
        self.step(s, days=5)
        self.assertEqual(s.phase, "gone")
        for action in (lambda: self.engine.feed(s, "berry"), lambda: self.engine.goodbye(s),
                       lambda: self.engine.pet(s)):
            with self.assertRaisesCode("gone"):
                action()
        self.engine.can_lay_egg(s)  # nessun errore
        with self.assertRaisesCode("already_alive"):
            self.engine.can_lay_egg(self.hatch())


class ClockAbuse(EngineCase):
    def test_clock_backwards_freezes_time(self):
        s = self.hatch()
        self.step(s, hours=5)
        snapshot = s.to_dict()
        self.clock.advance(days=-3)
        self.assertFalse(self.engine.advance(s))
        self.assertEqual(s.to_dict(), snapshot)
        self.assertTrue(self.engine.status(s)["clock_behind"])
        # le azioni non scrivono momenti nel passato
        s.needs["satiety"] = 50
        self.engine.feed(s, "berry")
        self.assertGreaterEqual(s.events[-1]["at"], s.last_tick)
        # quando l'orologio torna avanti si riparte da dove eravamo
        self.clock.advance(days=3, hours=1)
        self.engine.advance(s)
        self.assertAlmostEqual(s.last_tick - snapshot["last_tick"], 3600, delta=60)

    def test_clock_far_forward_is_handled_quickly(self):
        s = self.hatch()
        self.clock.advance(days=3650)
        t0 = time.monotonic()
        self.engine.advance(s)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(s.phase, "gone")
        self.assertAlmostEqual(s.last_tick, self.clock.now(), delta=60)
        # ancora più avanti: lo stato fermo non costa nulla
        self.clock.advance(days=3650)
        t0 = time.monotonic()
        self.engine.advance(s)
        self.assertLess(time.monotonic() - t0, 0.1)

    def test_small_steps_and_one_big_step_give_same_result(self):
        cfg = default_cfg()
        a_clock, b_clock = FakeClock(START, tz=ROME), FakeClock(START, tz=ROME)
        a_eng, b_eng = Engine(cfg, a_clock), Engine(cfg, b_clock)
        a = a_eng.new_egg()
        b = from_dict(a.to_dict())
        for _ in range(48 * 4):
            a_clock.advance(minutes=15)
            a_eng.advance(a)
        b_clock.advance(hours=48)
        b_eng.advance(b)
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_seeded_randomness_is_reproducible(self):
        s1 = self.hatch()
        s2 = from_dict(s1.to_dict())
        for s in (s1, s2):
            s.needs["satiety"] = 10
            self.engine.feed(s, "berry")
        self.assertEqual(s1.next_poop_at, s2.next_poop_at)


class StatusView(EngineCase):
    KEYS = {"schema", "notices", "spirit_id", "phase", "form", "line", "season", "born_at", "age_seconds",
            "phase_ends_at", "needs", "weight", "mood", "animation", "sick", "asleep",
            "napping", "nap_ends_at", "away", "away_since", "favorite_food", "garden", "story_told", "light_on", "poops", "care_mistakes", "alerts", "clock_behind", "left_at",
            "leave_reason", "events"}

    def test_status_schema_is_stable(self):
        s = self.hatch()
        st = self.engine.status(s)
        self.assertEqual(set(st), self.KEYS)
        self.assertEqual(set(st["needs"]), set(NEEDS))
        self.assertTrue(all(isinstance(v, int) for v in st["needs"].values()))
        self.assertEqual(self.engine.status(None), {"schema": 1, "notices": [], "phase": "none"})

    def test_moods(self):
        s = self.hatch()
        self.assertEqual(self.engine.mood(s), "happy")
        s.needs.update(satiety=50, happiness=50, hygiene=50)
        self.assertEqual(self.engine.mood(s), "calm")
        s.needs.update(satiety=25, happiness=25, hygiene=25)
        self.assertEqual(self.engine.mood(s), "bored")
        s.needs["satiety"] = 10
        self.assertEqual(self.engine.mood(s), "sad")
        self.assertIn("hungry", self.engine.alerts(s))


if __name__ == "__main__":
    unittest.main()


class Pace(unittest.TestCase):
    def drop_after(self, pace, hours=3):
        from tests.helpers import START, ROME
        from moriko.clock import FakeClock
        cfg = default_cfg()
        cfg["pace"] = pace
        clock = FakeClock(START, tz=ROME)
        eng = Engine(cfg, clock)
        s = eng.new_egg()
        clock.advance(minutes=11)
        eng.advance(s)
        before = dict(s.needs)
        clock.advance(hours=hours)
        eng.advance(s)
        return {k: before[k] - s.needs[k] for k in ("satiety", "happiness", "hygiene", "energy")}

    def test_relaxed_is_slower_and_demanding_faster(self):
        relaxed, normal, demanding = (self.drop_after(p) for p in ("relaxed", "normal", "demanding"))
        for k in normal:
            self.assertAlmostEqual(relaxed[k], normal[k] * 0.6, places=3)
            self.assertAlmostEqual(demanding[k], normal[k] * 1.5, places=3)
