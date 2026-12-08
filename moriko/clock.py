"""Orologio iniettabile: quello vero per l'uso normale, quello finto per i test."""

from __future__ import annotations

import time
from datetime import datetime, tzinfo


class Clock:
    """Orologio reale. tz=None usa il fuso orario del sistema."""

    tz: tzinfo | None = None

    def now(self) -> float:
        return time.time()

    def local(self, ts: float) -> datetime:
        return datetime.fromtimestamp(ts, tz=self.tz)


class FakeClock(Clock):
    """Orologio finto: il tempo avanza solo quando lo dici tu."""

    def __init__(self, start: float, tz: tzinfo | None = None) -> None:
        self._now = float(start)
        self.tz = tz

    def now(self) -> float:
        return self._now

    def set(self, ts: float) -> None:
        self._now = float(ts)

    def advance(self, seconds: float = 0, *, minutes: float = 0, hours: float = 0,
                days: float = 0) -> None:
        self._now += seconds + minutes * 60 + hours * 3600 + days * 86400
