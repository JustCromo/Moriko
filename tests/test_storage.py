import json
import os
import stat
import subprocess
import sys
import threading
import unittest
from pathlib import Path

from moriko import storage
from moriko.lines import LINES
from moriko.errors import MorikoError

from .helpers import DiskCase

ROOT = Path(__file__).resolve().parent.parent


class SaveLoad(DiskCase):
    def test_roundtrip_and_permissions(self):
        self.hatch_on_disk()
        self.assertEqual(stat.S_IMODE(os.stat(self.data).st_mode), 0o700)
        for f in ("state.json", "state.json.bak"):
            self.assertEqual(stat.S_IMODE(os.stat(self.data / f).st_mode), 0o600)
        raw = json.loads((self.data / "state.json").read_text())
        self.assertEqual(raw["phase"], "baby")
        self.assertEqual(self.app.status()["phase"], "baby")

    def test_loose_dir_permissions_are_tightened(self):
        self.app.egg()
        os.chmod(self.data, 0o755)
        self.app.status()
        self.assertEqual(stat.S_IMODE(os.stat(self.data).st_mode), 0o700)

    def test_no_temp_files_left_behind(self):
        self.hatch_on_disk()
        for _ in range(5):
            self.clock.advance(minutes=5)
            self.app.status()
        self.assertEqual([p for p in os.listdir(self.data) if p.endswith(".tmp")], [])

    def test_status_does_not_rewrite_within_same_minute(self):
        self.hatch_on_disk()
        mtime = os.stat(self.data / "state.json").st_mtime_ns
        self.clock.advance(seconds=20)
        self.app.status()
        self.assertEqual(os.stat(self.data / "state.json").st_mtime_ns, mtime)

    def test_refused_action_still_saves_elapsed_time(self):
        self.hatch_on_disk()
        self.clock.advance(hours=1)
        with self.assertRaisesCode("not_sick"):
            self.app.medicine()
        raw = json.loads((self.data / "state.json").read_text())
        self.assertAlmostEqual(raw["last_tick"], self.clock.now(), delta=60)


class Tampering(DiskCase):
    def _tamper(self, mutate):
        self.hatch_on_disk()
        self.clock.advance(minutes=2)
        self.app.status()  # così esiste anche un .bak valido
        path = self.data / "state.json"
        raw = json.loads(path.read_text())
        mutate(raw)
        path.write_text(json.dumps(raw))

    def _corrupt_files(self):
        return [p for p in os.listdir(self.data) if ".corrupt-" in p]

    def test_absurd_values_are_rejected_and_backup_restored(self):
        cases = {
            "needs too high": lambda r: r["needs"].update(satiety=1e9),
            "needs negative": lambda r: r["needs"].update(health=-1),
            "need is string": lambda r: r["needs"].update(health="100"),
            "need is bool": lambda r: r["needs"].update(health=True),
            "missing need": lambda r: r["needs"].pop("energy"),
            "unknown phase": lambda r: r.update(phase="dragon"),
            "phase/form mismatch": lambda r: r.update(phase="adult", form="mokko"),
            "born in future": lambda r: r.update(born_at=r["last_tick"] + 99999),
            "year 3000": lambda r: r.update(last_tick=32503680000),
            "bad spirit id": lambda r: r.update(spirit_id="../../etc"),
            "events not increasing": lambda r: r.update(events=r["events"] * 2),
            "event bad detail": lambda r: r["events"].append(
                {"id": r["event_seq"] + 1, "type": "poop", "at": r["last_tick"],
                 "detail": "<script>"}),
            "poop beyond seq": lambda r: r.update(poops=[{"id": 99, "x": 0.5, "at": r["last_tick"],
                                                         "awake_minutes": 0, "counted": False}]),
            "poop x outside line": lambda r: r.update(
                poop_seq=1, poops=[{"id": 1, "x": 7, "at": r["last_tick"], "awake_minutes": 0,
                                    "counted": False}]),
            "huge counter": lambda r: r.update(care_mistakes=10**30),
            "version": lambda r: r.update(version=2),
            "root list": lambda r: (r.clear(), r.update(version=[1])),
            "gone without reason": lambda r: r.update(phase="gone"),
        }
        for label, mutate in cases.items():
            with self.subTest(label):
                self.tearDown()
                self.setUp()
                self._tamper(mutate)
                st = self.app.status()
                self.assertEqual(st["phase"], "baby", label)
                self.assertIn("recovered_backup", st["notices"])
                self.assertEqual(len(self._corrupt_files()), 1)

    def test_not_json_nan_and_deep_nesting(self):
        for label, payload in {
            "garbage": b"\x00\xffnot json",
            "nan": None,
            "deep": b"[" * 100000 + b"]" * 100000,
            "empty": b"",
        }.items():
            with self.subTest(label):
                self.tearDown()
                self.setUp()
                self.hatch_on_disk()
                self.clock.advance(minutes=2)
                self.app.status()
                path = self.data / "state.json"
                if payload is None:
                    payload = path.read_bytes().replace(b'"satiety": 80', b'"satiety": NaN', 1)
                    payload = payload.replace(b'"health": 100', b'"health": NaN')
                path.write_bytes(payload)
                st = self.app.status()
                self.assertIn("recovered_backup", st["notices"])

    def test_huge_file_rejected_without_reading_it_all(self):
        self.hatch_on_disk()
        self.clock.advance(minutes=2)
        self.app.status()
        with open(self.data / "state.json", "wb") as fh:
            fh.truncate(50 * 1024 * 1024)  # file sparso, non occupa disco
        self.assertIn("recovered_backup", self.app.status()["notices"])

    def test_corrupt_without_backup_moves_file_and_reports(self):
        self.app.egg()  # nessun .bak ancora
        (self.data / "state.json").write_text("{broken")
        with self.assertRaisesCode("state_corrupt"):
            self.app.status()
        self.assertEqual(len(self._corrupt_files()), 1)
        self.assertEqual(self.app.status()["phase"], "none")  # niente azzeramenti silenziosi

    def test_corrupt_backup_too(self):
        self._tamper(lambda r: r.update(phase="x"))
        (self.data / "state.json.bak").write_text("[]")
        with self.assertRaisesCode("state_corrupt"):
            self.app.status()


class Legacy(DiskCase):
    def test_old_state_and_album_with_a_name_still_load(self):
        """Il nome proprio non esiste più: i file vecchi che lo contengono restano validi."""
        self.hatch_on_disk()
        path = self.data / "state.json"
        raw = json.loads(path.read_text())
        raw["name"] = "Pino"
        raw["event_seq"] += 1
        raw["events"].append({"id": raw["event_seq"], "type": "named", "at": raw["last_tick"],
                              "detail": ""})
        path.write_text(json.dumps(raw))
        st = self.app.status()
        self.assertEqual(st["notices"], [])
        self.assertNotIn("name", st)
        self.clock.advance(days=5)
        self.app.status()
        album = json.loads((self.data / "album.json").read_text())
        album["entries"][0]["name"] = "Pino"
        (self.data / "album.json").write_text(json.dumps(album))
        entries, notices = self.app.album()
        self.assertEqual((len(entries), notices), (1, []))


class Symlinks(DiskCase):
    def test_state_symlink_is_refused_and_target_untouched(self):
        self.app.egg()
        target = self.root / "victim.txt"
        target.write_text("precious")
        state = self.data / "state.json"
        state.unlink()
        state.symlink_to(target)
        with self.assertRaisesCode("unsafe_path"):
            self.app.status()
        self.assertEqual(target.read_text(), "precious")
        self.assertTrue(state.is_symlink())

    def test_data_dir_symlink_is_refused(self):
        real = self.root / "elsewhere"
        real.mkdir()
        self.data.parent.mkdir(parents=True, exist_ok=True)
        self.data.symlink_to(real)
        with self.assertRaisesCode("unsafe_path"):
            self.app.egg()
        self.assertEqual(os.listdir(real), [])

    def test_lock_symlink_is_refused(self):
        self.app.egg()
        target = self.root / "victim"
        target.write_text("x")
        (self.data / "lock").unlink()
        (self.data / "lock").symlink_to(target)
        with self.assertRaisesCode("unsafe_path"):
            self.app.status()

    def test_state_is_directory_or_fifo(self):
        self.data.mkdir(parents=True)
        os.chmod(self.data, 0o700)
        (self.data / "state.json").mkdir()
        with self.assertRaisesCode("unsafe_path"):
            self.app.status()
        (self.data / "state.json").rmdir()
        os.mkfifo(self.data / "state.json")
        with self.assertRaisesCode("unsafe_path"):  # niente blocco in lettura
            self.app.status()

    def test_backup_symlink_is_not_followed_on_write(self):
        self.hatch_on_disk()
        target = self.root / "victim"
        target.write_text("precious")
        bak = self.data / "state.json.bak"
        bak.unlink()
        bak.symlink_to(target)
        self.clock.advance(minutes=5)
        self.app.status()  # riscrive il .bak: deve sostituire il collegamento, non seguirlo
        self.assertEqual(target.read_text(), "precious")
        self.assertFalse(bak.is_symlink())

    def test_album_symlink_is_refused(self):
        self.app.egg()
        target = self.root / "victim"
        target.write_text("x")
        (self.data / "album.json").symlink_to(target)
        with self.assertRaisesCode("unsafe_path"):
            self.app.album()


class Album(DiskCase):
    def _neglect_until_gone(self):
        self.hatch_on_disk()
        self.clock.advance(days=5)
        st = self.app.status()
        self.assertEqual(st["phase"], "gone")
        return st

    def test_departure_is_recorded_once(self):
        self._neglect_until_gone()
        for _ in range(3):
            self.clock.advance(hours=1)
            self.app.status()
        entries, _ = self.app.album()
        self.assertEqual(len(entries), 1)
        self.assertIn(entries[0]["form"], [line.baby for line in LINES.values()])
        self.assertNotIn("name", entries[0])
        self.assertIn(entries[0]["reason"], ("neglect", "illness"))

    def test_departure_recorded_even_if_egg_is_the_next_command(self):
        self.hatch_on_disk()
        self.clock.advance(days=5)  # se ne va durante questo intervallo...
        self.app.egg()               # ...e il primo comando è già "egg"
        entries, _ = self.app.album()
        self.assertEqual(len(entries), 1)
        self.assertEqual(self.app.status()["phase"], "egg")

    def test_several_spirits(self):
        self._neglect_until_gone()
        self.app.egg()
        self.clock.advance(days=5)
        self.app.status()
        entries, _ = self.app.album()
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(entries[0]["spirit_id"], entries[1]["spirit_id"])

    def test_corrupt_album_is_reset_with_notice(self):
        self._neglect_until_gone()
        (self.data / "album.json").write_text('{"version":1,"entries":[{"spirit_id":1}]}')
        (self.data / "album.json.bak").unlink(missing_ok=True)
        entries, notices = self.app.album()
        self.assertEqual(entries, [])
        self.assertIn("album_reset", notices)

    def test_corrupt_album_recovered_from_backup(self):
        self._neglect_until_gone()
        self.app.egg()
        self.clock.advance(days=5)
        self.app.status()  # secondo salvataggio: il .bak contiene il primo spiritello
        (self.data / "album.json").write_text("nope")
        entries, notices = self.app.album()
        self.assertEqual(len(entries), 1)
        self.assertIn("album_recovered", notices)


class Concurrency(DiskCase):
    def test_lock_busy_times_out(self):
        self.app.egg()
        storage.LOCK_TIMEOUT, old = 0.2, storage.LOCK_TIMEOUT
        try:
            entered, release = threading.Event(), threading.Event()

            def hold():
                with self.store.locked():
                    entered.set()
                    release.wait(5)
            th = threading.Thread(target=hold)
            th.start()
            entered.wait(5)
            with self.assertRaisesCode("busy"):
                self.app.status()
            release.set()
            th.join()
        finally:
            storage.LOCK_TIMEOUT = old
        self.app.status()

    def test_parallel_processes_keep_state_valid(self):
        env = dict(os.environ, XDG_DATA_HOME=str(self.root / "data"),
                   XDG_CONFIG_HOME=str(self.root / "config"), PYTHONPATH=str(ROOT))
        import time as _time
        self.clock.set(_time.time() - 3600)   # uovo di un'ora fa: per i processi è già schiuso
        self.app.egg()
        script = ("import sys\nfrom moriko.cli import main\n"
                  "for i in range(10):\n"
                  "    main(['light', 'on' if i % 2 else 'off'])\n"
                  "    main(['status', '--json'])\n")
        procs = [subprocess.Popen([sys.executable, "-c", script], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                 for _ in range(4)]
        for p in procs:
            _, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err)
        data = self.data
        from moriko.state import from_dict
        state = from_dict(json.loads((data / "state.json").read_text()))
        self.assertNotEqual(state.phase, "egg")
        # 4 processi x 10 cambi di luce: nessuna scrittura persa
        self.assertEqual(sum(1 for e in state.events if e["type"] == "light"), 40)
        self.assertEqual([p for p in os.listdir(data) if p.endswith(".tmp")], [])


if __name__ == "__main__":
    unittest.main()


class StagePresence(DiskCase):
    def test_stage_lock(self):
        self.assertFalse(self.store.stage_running())
        fd = self.store.hold_stage_lock()
        self.assertIsNotNone(fd)
        self.assertTrue(self.store.stage_running())
        self.assertIsNone(self.store.hold_stage_lock())      # un solo palco
        os.close(fd)                                          # palco chiuso o in crash
        self.assertFalse(self.store.stage_running())

    def test_stage_lock_symlink_refused(self):
        self.store.ensure_dir()
        target = self.root / "victim"
        target.write_text("x")
        self.store.stage_lock_path.symlink_to(target)
        self.assertFalse(self.store.stage_running())
        with self.assertRaisesCode("unsafe_path"):
            self.store.hold_stage_lock()
        self.assertEqual(target.read_text(), "x")

    def test_shower_offers_with_stage_and_bathes_without(self):
        self.hatch_on_disk()
        self.clock.advance(hours=3)
        how, st = self.app.shower()
        self.assertEqual(how, "bathed")
        self.assertEqual(st["events"][-1]["type"], "bathed")
        fd = self.store.hold_stage_lock()
        try:
            how, st = self.app.shower()
            self.assertEqual(how, "offered")
            self.assertEqual(st["events"][-1]["type"], "shower_offered")
        finally:
            os.close(fd)

    def test_shower_refused_while_asleep(self):
        self.hatch_on_disk()
        from .helpers import local_ts
        self.clock.set(local_ts(2026, 3, 2, 23, 30))
        fd = self.store.hold_stage_lock()
        try:
            with self.assertRaisesCode("asleep"):
                self.app.shower()
        finally:
            os.close(fd)
