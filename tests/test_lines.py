"""Linee evolutive lette da sprites.json: uovo a caso, evoluzioni, file manomessi."""

import copy
import json
import os
import random
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from moriko import lines as lines_mod
from moriko import storage
from moriko.lines import GRADES, LINES, LinesError
from moriko.stage import sprites as sprites_mod
from moriko.stage.actor import Actor
from moriko.state import InvalidState, from_dict
from moriko.ui import viewmodel as vm

from .helpers import DAY, DiskCase, EngineCase, local_ts
from .test_stage import REAL, ev, needs, status

CERTAIN = {"great": {"great": 1, "normal": 0, "neglected": 0},
           "good": {"great": 0, "normal": 1, "neglected": 0},
           "poor": {"great": 0, "normal": 0, "neglected": 1}}


def raw_sprites() -> dict:
    return json.loads((REAL / "sprites.json").read_text())


class ReadFromSpritesJson(unittest.TestCase):
    def test_three_lines_as_in_the_readme(self):
        self.assertEqual(list(LINES), ["muschio", "ruscello", "roccia"])
        r = LINES["ruscello"]
        self.assertEqual((r.egg, r.baby, r.teen), ("gocciolo", "puru", "pururin"))
        self.assertEqual(r.adult, {"great": "kawappi", "normal": "hasupon",
                                   "neglected": "doromochi"})
        self.assertEqual(len(lines_mod.FORMS), 18)
        self.assertEqual(lines_mod.grade_of("sabikko"), "neglected")
        self.assertIsNone(lines_mod.grade_of("koro"))
        self.assertEqual(lines_mod.lineage("kirarin"), ("koro", "korokko", "kirarin"))
        self.assertEqual(lines_mod.lineage("geodino"), ())
        self.assertEqual(lines_mod.lineage("nessuno"), ())

    def test_code_follows_whatever_the_file_says(self):
        raw = raw_sprites()
        raw["lines"]["muschio"]["adult"]["great"], raw["lines"]["muschio"]["adult"]["normal"] = \
            "kinopon", "hotaruppi"
        lines, _ = lines_mod.parse(raw)
        self.assertEqual(lines["muschio"].adult["great"], "kinopon")

    def test_tampered_lines_are_refused(self):
        def bad(change):
            raw = raw_sprites()
            change(raw)
            with self.assertRaises(LinesError):
                lines_mod.parse(raw)
        bad(lambda r: r.pop("lines"))
        bad(lambda r: r.update(lines={}))
        bad(lambda r: r.update(lines=[]))
        bad(lambda r: r["lines"].update({f"l{i}": {} for i in range(40)}))
        bad(lambda r: r["lines"]["roccia"].pop("teen"))
        bad(lambda r: r["lines"]["roccia"].update(extra="x"))
        bad(lambda r: r["lines"]["roccia"]["adult"].pop("neglected"))
        bad(lambda r: r["lines"]["roccia"]["adult"].update(legend="x"))
        bad(lambda r: r["lines"]["roccia"].update(baby="mokko"))          # forma in due linee
        bad(lambda r: r["lines"]["roccia"].update(teen="koro"))           # due volte nella stessa
        bad(lambda r: r["lines"]["roccia"].update(baby="../../etc"))
        bad(lambda r: r["lines"]["roccia"].update(baby="Koro"))
        bad(lambda r: r["lines"]["roccia"].update(baby=7))
        bad(lambda r: r["lines"].update({"Roccia!": r["lines"].pop("roccia")}))
        bad(lambda r: r["characters"].pop("kirarin"))                     # forma senza sprite
        bad(lambda r: r.update(characters=[]))

    def test_unsafe_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "real.json").write_text(json.dumps(raw_sprites()))
            os.symlink(root / "real.json", root / "sprites.json")
            with self.assertRaises(LinesError):
                lines_mod.load(root)
            os.unlink(root / "sprites.json")
            (root / "sprites.json").write_text(" " * (lines_mod.MAX_JSON_BYTES + 1))
            with self.assertRaises(LinesError):
                lines_mod.load(root)
            (root / "sprites.json").write_text("{nope")
            with self.assertRaises(LinesError):
                lines_mod.load(root)
            with self.assertRaises(LinesError):
                lines_mod.load(root / "manca")

    def test_every_egg_needs_its_hatch_animation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sprites"
            shutil.copytree(REAL, root)
            meta = raw_sprites()
            meta["characters"]["gocciolo"]["animations"].pop("hatch")
            (root / "sprites.json").write_text(json.dumps(meta))
            with self.assertRaises(sprites_mod.SpriteError):
                sprites_mod.load(root)


class RandomEgg(EngineCase):
    def test_each_new_egg_gets_a_random_line(self):
        eggs = [self.engine.new_egg() for _ in range(120)]
        count = Counter(s.line for s in eggs)
        self.assertEqual(set(count), set(LINES))
        self.assertTrue(all(n >= 20 for n in count.values()), count)   # più o meno alla pari
        for s in eggs:
            self.assertEqual(s.form, LINES[s.line].egg)

    def test_line_depends_only_on_the_seed(self):
        s = self.engine.new_egg()
        self.assertEqual(random.Random(f"{s.rng_seed}:line").choice(list(LINES)), s.line)

    def test_whole_life_of_each_line(self):
        self.cfg["evolution"] = copy.deepcopy(CERTAIN)
        for name, line in LINES.items():
            s = self.hatch(name)
            self.assertEqual(s.form, line.baby)
            self.assertIn("hatched", [e["type"] for e in s.events])
            self.live(s, 2 * 24 + 1, self.good_care)
            self.assertEqual((s.phase, s.form), ("teen", line.teen))
            self.live(s, 5 * 24, self.good_care)
            self.assertEqual((s.phase, s.form), ("adult", line.adult["great"]))
            self.assertIn(f"{line.teen}_{line.adult['great']}",
                          [e.get("detail") for e in s.events if e["type"] == "evolved"])
            self.assertEqual(self.engine.status(s)["line"], name)
            from_dict(json.loads(json.dumps(s.to_dict())))

    def test_neglected_adult_of_the_stream(self):
        self.cfg["evolution"] = copy.deepcopy(CERTAIN)
        s = self.hatch("ruscello")
        s.care_mistakes = 50
        self.live(s, 7 * 24 + 1, lambda s: s.needs.update(
            satiety=90.0, happiness=90.0, hygiene=90.0, energy=90.0, health=100.0))
        self.assertEqual(s.form, "doromochi")

    def test_only_glowing_spirits_glow_in_the_evening(self):
        self.cfg["evolution"] = copy.deepcopy(CERTAIN)
        for name, glows in (("roccia", True), ("ruscello", False), ("muschio", True)):
            s = self.hatch(name)
            s.phase, s.form = "adult", LINES[name].adult["great"]
            s.needs.update(satiety=90.0, happiness=90.0, hygiene=90.0, energy=90.0)
            self.clock.set(local_ts(2026, 3, 2, 20))
            s.last_tick = self.clock.now()
            self.assertEqual(self.engine.animation(s) == "glow", glows, name)


class StateOnDisk(EngineCase):
    def test_form_must_belong_to_the_line(self):
        raw = self.hatch("roccia").to_dict()
        from_dict(raw)
        for bad in ({"line": "muschio"}, {"line": "lava"}, {"line": 3}, {"line": None},
                    {"form": "puru"}, {"phase": "teen"}, {"phase": "adult", "form": "kawappi"}):
            with self.assertRaises(InvalidState, msg=bad):
                from_dict(dict(raw, **bad))
        ok = dict(raw, phase="adult", form="sabikko")
        self.assertEqual(from_dict(ok).form, "sabikko")

    def test_states_saved_before_the_lines_still_load(self):
        raw = self.hatch().to_dict()
        raw.pop("line")
        raw["phase"] = "mokko"                     # vecchio nome della fase
        s = from_dict(raw)
        self.assertEqual((s.phase, s.line, s.form), ("baby", "muschio", "mokko"))
        raw.update(phase="mokkun", form="mokkun")
        self.assertEqual(from_dict(raw).phase, "teen")
        raw.update(phase="gone", form="kinopon", final_phase="mokkun", leave_reason="neglect",
                   left_at=raw["last_tick"])
        self.assertEqual(from_dict(raw).final_phase, "teen")


class AlbumOnDisk(DiskCase):
    def test_old_album_entries_still_load(self):
        self.store.album_path.parent.mkdir(parents=True, exist_ok=True)
        self.store.album_path.write_text(json.dumps({"version": 1, "entries": [{
            "spirit_id": "a" * 16, "form": "mokkun", "final_phase": "mokkun",
            "born_at": 1_700_000_000, "left_at": 1_700_100_000, "reason": "neglect",
            "care_mistakes": 4, "weight": 9}]}))
        entries, _ = self.app.album()
        self.assertEqual(entries[0]["final_phase"], "teen")


class Collection(unittest.TestCase):
    def test_album_has_every_form_of_every_line(self):
        self.assertEqual(len(vm.COLLECTION), 15)
        self.assertFalse(set(vm.COLLECTION) & set(lines_mod.EGG_FORMS))
        rows = vm.collection([{"form": "doromochi"}], {"form": "korokko"}, lambda k, **_: k)
        seen = [f for f, _, ok in rows if ok]
        self.assertEqual(seen, ["puru", "pururin", "doromochi", "koro", "korokko"])


class StageFollowsTheLine(unittest.TestCase):
    def setUp(self):
        self.actor = Actor(sprites_mod.load(REAL), scale=3, rng=random.Random(1))
        self.actor.resize(1920)

    def test_hatches_from_its_own_egg(self):
        a = self.actor
        a.sync(dict(status(phase="egg", form="geodino"), line="roccia"), 10.0)
        a.sync(dict(status(phase="baby", form="koro", events=[ev(1, "hatched")]),
                    line="roccia"), 11.0)
        self.assertEqual(a.current(), ("geodino", "hatch"))

    def test_every_neglected_adult_is_grumpy(self):
        for line in LINES.values():
            self.actor.sync(dict(status(phase="adult", form=line.adult["neglected"]),
                                 needs=needs()), 10.0)
            self.assertGreater(self.actor.fidget_weights().get("huff", 0), 0, line.name)
            self.actor.sync(dict(status(phase="adult", form=line.adult["great"]),
                                 needs=needs()), 10.0)
            self.assertEqual(self.actor.fidget_weights().get("huff", 0), 0, line.name)

    def test_evolution_ceremony_works_for_new_lines(self):
        a = self.actor
        a.sync(dict(status(phase="teen", form="pururin"), line="ruscello"), 10.0)
        a.sync(dict(status(phase="adult", form="kawappi",
                           events=[ev(1, "evolved", "pururin_kawappi")]), line="ruscello"), 11.0)
        self.assertIsNotNone(a.evolution)
        self.assertEqual((a.evolution.old, a.evolution.new), ("pururin", "kawappi"))
