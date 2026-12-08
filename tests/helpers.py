from __future__ import annotations

import copy
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from moriko import config as config_mod
from moriko.app import App
from moriko.clock import FakeClock
from moriko.engine import Engine
from moriko.errors import MorikoError
from moriko.state import State
from moriko.storage import Store

ROME = ZoneInfo("Europe/Rome")
HOUR = 3600
DAY = 86400


def local_ts(y: int, mo: int, d: int, h: int = 0, mi: int = 0, tz=ROME) -> float:
    return datetime(y, mo, d, h, mi, tzinfo=tz).timestamp()


# Lunedì 2 marzo 2026, 8:00 ora di Roma (prima del cambio dell'ora legale del 29 marzo)
START = local_ts(2026, 3, 2, 8, 0)


def default_cfg(**overrides: dict) -> dict:
    cfg = config_mod.load_defaults()
    for section, values in overrides.items():
        if isinstance(values, dict):
            cfg[section].update(values)
        else:
            cfg[section] = values
    config_mod.validate(cfg, Path("<test>"))
    if cfg["language"] == "auto":
        cfg["language"] = "it"
    return cfg


class EngineCase(unittest.TestCase):
    """Motore puro, senza disco."""

    def setUp(self) -> None:
        self.clock = FakeClock(START, tz=ROME)
        self.cfg = default_cfg()
        self.engine = Engine(self.cfg, self.clock)

    def hatch(self, line: str = "muschio") -> State:
        s = self.engine.new_egg(line)
        self.step(s, minutes=11)
        self.assertEqual(s.phase, "baby")
        return s

    def step(self, s: State, *, minutes: float = 0, hours: float = 0, days: float = 0) -> None:
        self.clock.advance(minutes=minutes, hours=hours, days=days)
        self.engine.advance(s)

    def live(self, s: State, hours: float, care=None, every: float = 1.0) -> None:
        """Fa passare `hours` ore a passi di `every` ore, chiamando care(s) dopo ogni passo."""
        done = 0.0
        while done < hours and s.phase not in ("gone",):
            chunk = min(every, hours - done)
            self.step(s, hours=chunk)
            done += chunk
            if care is not None:
                care(s)

    # Un "padrone" attento: controlla ogni ora.
    def good_care(self, s: State) -> None:
        e = self.engine
        if s.phase not in ("baby", "teen", "adult", "mature"):
            return
        if s.poops:
            e.clean(s)
        if s.sick_since is not None:
            while s.sick_since is not None:
                e.medicine(s)
        if s.asleep:
            if s.light_on:
                e.set_light(s, False)
            return
        if s.needs["satiety"] < 75:
            e.feed(s, "berry")
        if s.needs["hygiene"] < 60:
            e.bathe(s)
        self.clock.advance(seconds=31)  # oltre l'attesa tra le carezze
        e.pet(s)
        self.clock.advance(seconds=31)
        e.pet(s)

    def assertRaisesCode(self, code: str):
        test = self

        class _Ctx:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                test.assertIsNotNone(exc_type, f"expected MorikoError({code})")
                test.assertTrue(issubclass(exc_type, MorikoError), f"got {exc_type}: {exc}")
                test.assertEqual(exc.code, code)
                return True
        return _Ctx()


class DiskCase(EngineCase):
    """Con disco: ogni test ha la sua cartella temporanea."""

    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(prefix="moriko-case-")
        self.root = Path(self._tmp.name)
        self.data = self.root / "data" / "moriko"
        self.store = Store(self.data)
        self.app = App(cfg=copy.deepcopy(self.cfg), clock=self.clock, store=self.store)
        # Ulteriore sicurezza: la cartella dei dati deve stare dentro quella temporanea.
        assert str(self.data).startswith(tempfile.gettempdir()) or "moriko-" in str(self.data)
        assert not str(self.data).startswith(os.path.expanduser("~/.local"))

    def tearDown(self) -> None:
        self._tmp.cleanup()
        super().tearDown()

    def hatch_on_disk(self) -> dict:
        self.app.egg()
        self.clock.advance(minutes=11)
        st = self.app.status()
        self.assertEqual(st["phase"], "baby")
        return st
