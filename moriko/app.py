"""Unisce motore e disco: ogni operazione = lock, carica, porta al presente, agisce, salva.

Lo usano la CLI e, dalle prossime tappe, il palco e la finestra dei comandi.
"""

from __future__ import annotations

import copy
from typing import Any, Callable

from . import config as config_mod
from .clock import Clock
from .engine import Engine
from .errors import MorikoError
from .state import State
from .storage import Store, album_entry

Action = Callable[[Engine, "State | None"], "tuple[State | None, Any]"]


class App:
    def __init__(self, cfg: dict | None = None, clock: Clock | None = None,
                 store: Store | None = None) -> None:
        self.cfg = cfg if cfg is not None else config_mod.load()
        self.clock = clock or Clock()
        self.store = store or Store()
        self.engine = Engine(self.cfg, self.clock)

    def run(self, action: Action) -> tuple[Any, dict]:
        """Esegue un'azione e restituisce (risultato, stato per le interfacce)."""
        notices: list[str] = []
        with self.store.locked():
            loaded = self.store.load_state(notices)
            s = copy.deepcopy(loaded)
            if s is not None:
                self.engine.advance(s)
                self._record_album(s, notices)  # prima dell'azione: "egg" lo sostituisce
            try:
                s, result = action(self.engine, s)
            except MorikoError:
                self._persist(loaded, s, notices)  # il tempo passato va salvato comunque
                raise
            self._persist(loaded, s, notices)
            return result, self.engine.status(s, notices)

    def _persist(self, loaded: State | None, s: State | None, notices: list[str]) -> None:
        if s is None:
            return
        self._record_album(s, notices)
        if loaded is None or loaded.to_dict() != s.to_dict():
            self.store.save_state(s, loaded)

    def _record_album(self, s: State, notices: list[str]) -> None:
        if s.phase == "gone" and not s.album_recorded:
            entries = self.store.load_album(notices)
            if all(e["spirit_id"] != s.spirit_id for e in entries):
                entries.append(album_entry(s))
                self.store.save_album(entries)
            s.album_recorded = True

    # --- operazioni -------------------------------------------------------

    def status(self) -> dict:
        return self.run(lambda e, s: (s, None))[1]

    def feed(self, food: str):
        return self.run(lambda e, s: (s, e.feed(s, food)))

    def clean(self, poop_id: int | None = None):
        return self.run(lambda e, s: (s, e.clean(s, poop_id)))

    def bathe(self):
        return self.run(lambda e, s: (s, e.bathe(s)))

    def shower(self):
        """Doccia: col palco aperto compare il soffione da trascinare, altrimenti subito.
        Restituisce ("offered" | "bathed", stato)."""
        if self.store.stage_running():
            return self.run(lambda e, s: (s, e.offer_shower(s) or "offered"))
        return self.run(lambda e, s: (s, e.bathe(s) or "bathed"))

    def offer_game(self, game: str):
        """Prepara un gioco sul palco: serve il palco aperto."""
        if not self.store.stage_running():
            raise MorikoError("no_stage")
        return self.run(lambda e, s: (s, e.offer_game(s, game)))

    def play(self, game: str, score: int):
        """Fine di una partita sul palco (lo chiama il palco). Restituisce (guadagno, stato)."""
        return self.run(lambda e, s: (s, e.play(s, game, score)))

    def guess(self, side: str):
        """Un turno di "da che parte guardo?". Restituisce ((guardato, vinto), stato)."""
        return self.run(lambda e, s: (s, e.guess(s, side)))

    def medicine(self):
        return self.run(lambda e, s: (s, e.medicine(s)))

    def pet(self, click: bool = False):
        return self.run(lambda e, s: (s, e.pet(s, click)))

    def nap(self):
        return self.run(lambda e, s: (s, e.nap(s)))

    def light(self, on: bool):
        return self.run(lambda e, s: (s, e.set_light(s, on)))

    def goodbye(self):
        return self.run(lambda e, s: (s, e.goodbye(s)))

    def egg(self):
        def lay(e: Engine, s: State | None):
            e.can_lay_egg(s)
            return e.new_egg(), None
        return self.run(lay)

    def album(self) -> tuple[list[dict], list[str]]:
        notices: list[str] = []
        with self.store.locked():
            return self.store.load_album(notices), notices
