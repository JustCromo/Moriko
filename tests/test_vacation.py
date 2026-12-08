"""Vacanza (la baby-sitter del bosco) e copia di sicurezza."""

import json
import os
import stat

from moriko.i18n import Texts
from moriko.state import InvalidState, from_dict
from moriko.storage import BACKUP_FORMAT
from moriko.ui import viewmodel as vm

from .helpers import DAY, DiskCase, EngineCase


class Vacation(EngineCase):
    def test_time_stops_while_away(self):
        s = self.hatch()
        self.engine.feed(s, "berry")
        before = dict(s.needs)
        age = self.engine.status(s)["age_seconds"]
        poop_at = s.next_poop_at
        self.engine.vacation(s, True)
        self.step(s, days=7)
        st = self.engine.status(s)
        self.assertEqual((st["mood"], st["alerts"], st["away"]), ("away", [], True))
        self.assertEqual(st["age_seconds"], age)                    # non invecchia
        self.assertEqual(s.needs, before)                           # niente fame
        self.assertEqual(s.phase, "mokko")                          # non cresce
        self.assertEqual(s.poops, [])                               # niente cacche
        self.assertAlmostEqual(s.next_poop_at - poop_at, 7 * DAY, delta=60)
        from_dict(json.loads(json.dumps(s.to_dict())))              # sempre uno stato valido

    def test_leaving_between_two_ticks_is_valid(self):
        s = self.hatch()
        self.clock.advance(seconds=37)          # l'orologio vero non è mai allineato ai passi
        self.engine.advance(s)
        self.engine.vacation(s, True)
        self.assertGreater(s.away_since, s.last_tick)
        from_dict(json.loads(json.dumps(s.to_dict())))
        self.step(s, hours=5)
        from_dict(json.loads(json.dumps(s.to_dict())))

    def test_coming_back_resumes_where_it_left(self):
        s = self.hatch()
        self.engine.vacation(s, True)
        self.step(s, days=30)                       # un mese: senza vacanza se ne andrebbe
        self.engine.vacation(s, False)
        self.assertFalse(self.engine.status(s)["away"])
        self.assertEqual([e["detail"] for e in s.events if e["type"] == "vacation"],
                         ["start", "end"])
        self.step(s, hours=1)
        self.assertNotEqual(s.phase, "gone")
        self.engine.feed(s, "berry")                # si può tornare a giocarci

    def test_actions_are_refused_while_away(self):
        s = self.hatch()
        self.engine.vacation(s, True)
        for fn in (lambda: self.engine.feed(s, "berry"), lambda: self.engine.pet(s),
                   lambda: self.engine.nap(s), lambda: self.engine.set_light(s, False),
                   lambda: self.engine.vacation(s, True)):
            with self.assertRaisesCode("away"):
                fn()

    def test_not_for_eggs_or_twice_home(self):
        s = self.engine.new_egg()
        with self.assertRaisesCode("is_egg"):
            self.engine.vacation(s, True)
        with self.assertRaisesCode("not_away"):
            self.engine.vacation(s, False)
        with self.assertRaisesCode("no_spirit"):
            self.engine.vacation(None, True)

    def test_a_nap_ends_when_leaving(self):
        s = self.hatch()
        s.needs["energy"] = 30.0
        self.engine.nap(s)
        self.engine.vacation(s, True)
        self.assertIsNone(s.nap_until)
        from_dict(json.loads(json.dumps(s.to_dict())))

    def test_tampered_vacation_is_rejected(self):
        s = self.hatch()
        self.engine.vacation(s, True)
        raw = s.to_dict()
        for bad in ({"away_since": raw["last_tick"] + 7200}, {"away_since": "ieri"},
                    {"phase": "egg", "form": "ghiandino"}):
            with self.assertRaises(InvalidState):
                from_dict(dict(raw, **bad))
        old = dict(raw)
        del old["away_since"]                      # stati salvati prima della vacanza
        self.assertIsNone(from_dict(old).away_since)

    def test_away_view_offers_only_coming_home(self):
        s = self.hatch()
        self.engine.vacation(s, True)
        t = Texts("it")
        view = vm.build(self.engine.status(s), t, self.cfg, self.clock.now())
        self.assertEqual(view.kind, "away")
        self.assertEqual([a.command for a in view.actions], [("vacation", "off")])
        self.assertEqual((view.needs, view.alerts), ((), ()))
        self.assertIn("baby-sitter", view.message)


class Backup(DiskCase):
    def test_backup_and_restore_round_trip(self):
        self.hatch_on_disk()
        self.app.feed("berry")
        path = self.root / "copia.json"
        self.app.backup(path)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        data = json.loads(path.read_text())
        self.assertEqual(data["format"], BACKUP_FORMAT)
        saved = dict(data["state"]["needs"])

        self.clock.advance(days=40)               # nel frattempo... se ne sarebbe andato
        st = self.app.restore(path, replace=True)
        self.assertEqual(st["phase"], "mokko")
        self.assertEqual({k: round(v) for k, v in saved.items()}, st["needs"])

    def test_restore_does_not_replace_a_living_spirit_by_mistake(self):
        self.hatch_on_disk()
        path = self.root / "copia.json"
        self.app.backup(path)
        with self.assertRaisesCode("restore_alive"):
            self.app.restore(path)

    def test_never_overwrites_or_follows_links(self):
        self.hatch_on_disk()
        target = self.root / "esistente.json"
        target.write_text("mio")
        with self.assertRaisesCode("backup_exists"):
            self.app.backup(target)
        self.assertEqual(target.read_text(), "mio")
        link = self.root / "link.json"
        link.symlink_to(self.root / "altrove.json")
        with self.assertRaisesCode("backup_exists"):
            self.app.backup(link)
        self.assertFalse((self.root / "altrove.json").exists())
        self.app.backup(target, overwrite=True)    # la finestra di salvataggio ha confermato
        self.assertEqual(json.loads(target.read_text())["format"], BACKUP_FORMAT)

    def test_bad_backups_are_refused_and_nothing_changes(self):
        self.hatch_on_disk()
        before = self.store.state_path.read_bytes()
        good = self.root / "buona.json"
        self.app.backup(good)
        data = json.loads(good.read_text())
        cases = {
            "vuoto.json": b"",
            "testo.json": b"ciao",
            "altro.json": json.dumps({"format": "altro", "version": 1}).encode(),
            "versione.json": json.dumps(dict(data, version=99)).encode(),
            "manomesso.json": json.dumps(dict(data, state=dict(data["state"], phase="boh"))).encode(),
            "album.json": json.dumps(dict(data, album={"version": 1, "entries": [1]})).encode(),
            "nan.json": good.read_bytes().replace(b'"weight": ', b'"weight": NaN, "x": '),
            "enorme.json": b" " * (5 * 1024 * 1024),
        }
        for name, content in cases.items():
            p = self.root / name
            p.write_bytes(content)
            with self.assertRaisesCode("backup_invalid"):
                self.app.restore(p, replace=True)
        link = self.root / "link.json"
        link.symlink_to(good)
        with self.assertRaisesCode("unsafe_path"):
            self.app.restore(link, replace=True)
        with self.assertRaisesCode("unsafe_path"):
            self.app.restore(self.root, replace=True)       # una cartella
        self.assertEqual(self.store.state_path.read_bytes(), before)

    def test_album_is_merged_not_lost(self):
        self.hatch_on_disk()
        path = self.root / "copia.json"
        self.app.backup(path)
        data = json.loads(path.read_text())
        entry = {"spirit_id": "ab" * 8, "form": "kinopon", "final_phase": "mature",
                 "born_at": 1.8e9, "left_at": 1.8e9 + DAY, "reason": "farewell",
                 "care_mistakes": 0, "weight": 20.0}
        data["album"]["entries"] = [entry]
        path.write_text(json.dumps(data))
        self.app.restore(path, replace=True)
        self.assertEqual([e["spirit_id"] for e in self.app.album()[0]], ["ab" * 8])
