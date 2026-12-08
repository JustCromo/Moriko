"""Giochi: pallina, raccolta, "da che parte guardo?" (regole del motore, CLI, palco)."""

import json
import os

from moriko.errors import MorikoError
from moriko.state import from_dict

from .helpers import DiskCase, EngineCase, local_ts


class Rules(EngineCase):
    def playful(self):
        s = self.hatch()
        s.needs.update(happiness=30.0, energy=80.0)
        return s

    def test_ball_gives_happiness_costs_energy_and_weight(self):
        s = self.playful()
        w = s.weight
        gain = self.engine.play(s, "ball", 3)
        self.assertEqual(gain, 6)
        self.assertEqual(s.needs["happiness"], 36)
        self.assertEqual(s.needs["energy"], 75)
        self.assertLessEqual(s.weight, w)
        self.assertEqual(s.events[-1]["type"], "played")
        self.assertEqual(s.events[-1]["detail"], "ball_3")

    def test_scores_are_capped_per_game(self):
        s = self.playful()
        self.assertEqual(self.engine.play(s, "ball", 9999), 12)
        self.assertEqual(self.engine.play(s, "catch", 9999), 15)

    def test_hourly_limit_stops_spam(self):
        s = self.playful()
        total = sum(self.engine.play(s, "catch", 100) for _ in range(5))
        self.assertEqual(total, 40)               # 15 + 15 + 10 + 0 + 0
        self.clock.advance(minutes=61)
        s.needs["energy"] = 80.0
        self.assertEqual(self.engine.play(s, "catch", 100), 15)   # nuova ora

    def test_clock_moved_back_resets_window_safely(self):
        s = self.playful()
        self.engine.play(s, "catch", 100)
        s.play_window_start = self.clock.now() + 600   # finestra "nel futuro"
        self.assertEqual(self.engine.play(s, "catch", 100), 15)

    def test_weight_never_below_phase_base(self):
        s = self.playful()
        base = self.engine._weight_base(s.phase)
        s.weight = base
        for _ in range(3):
            s.needs["energy"] = 80.0
            self.engine.play(s, "ball", 1)
        self.assertEqual(s.weight, base)

    def test_guess_is_fair_and_rewards_more_on_win(self):
        s = self.playful()
        results = []
        for _ in range(40):
            s.needs.update(energy=80.0, happiness=0.0)
            s.play_window_start = None
            looked, win = self.engine.guess(s, "left")
            self.assertIn(looked, ("left", "right"))
            self.assertEqual(win, looked == "left")
            self.assertEqual(s.needs["happiness"], 4 if win else 1)
            self.assertEqual(s.events[-1]["detail"], f"{looked}_{'win' if win else 'lose'}")
            results.append(looked)
        self.assertEqual(set(results), {"left", "right"})

    def test_refusals(self):
        s = self.playful()
        s.needs["energy"] = 10
        for call in (lambda: self.engine.play(s, "ball", 1), lambda: self.engine.guess(s, "left"),
                     lambda: self.engine.offer_game(s, "ball")):
            with self.assertRaises(MorikoError) as ctx:
                call()
            self.assertEqual(ctx.exception.code, "too_tired")
        s.needs["energy"] = 80
        s.sick_since = s.last_tick
        with self.assertRaises(MorikoError) as ctx:
            self.engine.play(s, "ball", 1)
        self.assertEqual(ctx.exception.code, "too_sick")
        s.sick_since = None
        self.clock.set(local_ts(2026, 3, 2, 23, 30))
        self.engine.advance(s)
        with self.assertRaises(MorikoError) as ctx:
            self.engine.guess(s, "left")
        self.assertEqual(ctx.exception.code, "asleep")

    def test_absurd_input_is_usage(self):
        s = self.playful()
        for game, score in (("ball", -1), ("ball", 10_001), ("ball", 2.5), ("ball", True),
                            ("guess", 1), ("chess", 1), ("ball", "3")):
            with self.subTest(game=game, score=score):
                with self.assertRaises(MorikoError) as ctx:
                    self.engine.play(s, game, score)
                self.assertEqual(ctx.exception.code, "usage")
        for side in ("up", "", None):
            with self.assertRaises(MorikoError):
                self.engine.guess(s, side)
        with self.assertRaises(MorikoError):
            self.engine.offer_game(s, "chess")

    def test_no_play_without_spirit_or_as_egg(self):
        with self.assertRaises(MorikoError) as ctx:
            self.engine.guess(None, "left")
        self.assertEqual(ctx.exception.code, "no_spirit")
        egg = self.engine.new_egg()
        with self.assertRaises(MorikoError) as ctx:
            self.engine.play(egg, "ball", 1)
        self.assertEqual(ctx.exception.code, "is_egg")


class StateFields(EngineCase):
    def test_roundtrip_and_old_states(self):
        s = self.hatch()
        s.needs["energy"] = 80.0
        self.engine.play(s, "ball", 2)
        d = s.to_dict()
        again = from_dict(json.loads(json.dumps(d)))
        self.assertEqual(again.play_window_gain, d["play_window_gain"])
        d.pop("play_window_start")
        d.pop("play_window_gain")
        old = from_dict(d)                      # stato di una versione precedente
        self.assertEqual((old.play_window_start, old.play_window_gain), (None, 0.0))

    def test_tampered_fields_are_rejected(self):
        from moriko.state import InvalidState
        s = self.hatch()
        for key, val in (("play_window_gain", 1e9), ("play_window_gain", -1),
                         ("play_window_gain", "x"), ("play_window_start", 1.0),
                         ("play_window_start", s.last_tick + 86400)):
            d = s.to_dict()
            d[key] = val
            with self.subTest(key=key, val=val), self.assertRaises(InvalidState):
                from_dict(d)


class Commands(DiskCase):
    def setUp(self):
        super().setUp()
        self.hatch_on_disk()
        self.clock.advance(hours=1)

    def test_guess_round_without_stage(self):
        (looked, win), st = self.app.guess("right")
        self.assertEqual(st["events"][-1]["type"], "guessed")
        self.assertEqual(win, looked == "right")

    def test_stage_games_need_the_stage(self):
        with self.assertRaisesCode("no_stage"):
            self.app.offer_game("ball")
        fd = self.store.hold_stage_lock()
        try:
            _, st = self.app.offer_game("catch")
            self.assertEqual(st["events"][-1], {**st["events"][-1], "type": "game_offered",
                                                "detail": "catch"})
        finally:
            os.close(fd)
