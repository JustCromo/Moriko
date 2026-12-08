"""Errori di Moriko: un codice stabile, un codice d'uscita e i valori per il testo."""

from __future__ import annotations

# Codice d'uscita per ogni errore. 1 = azione non possibile adesso; 2 = uso o file non validi.
EXIT_CODES: dict[str, int] = {
    # azione non possibile adesso
    "no_spirit": 1,
    "is_egg": 1,
    "gone": 1,
    "waiting_goodbye": 1,
    "not_ready_goodbye": 1,
    "already_alive": 1,
    "stage_running": 1,
    "too_sick": 1,
    "too_tired": 1,
    "no_stage": 1,
    "asleep": 1,
    "napping": 1,
    "not_tired": 1,
    "full": 1,
    "not_sick": 1,
    "nothing_to_clean": 1,
    "no_such_poop": 1,
    # uso sbagliato, file o ambiente non validi
    "usage": 2,
    "internal": 2,
    "bad_time": 2,
    "config_invalid": 2,
    "config_unknown_key": 2,
    "config_bad_value": 2,
    "state_unreadable": 2,
    "state_corrupt": 2,
    "unsafe_path": 2,
    "busy": 2,
    "no_gui": 2,
    "no_layer_shell": 2,
    "no_desktop": 2,
    "sprites_invalid": 2,
}


class MorikoError(Exception):
    def __init__(self, code: str, **values: object) -> None:
        if code not in EXIT_CODES:
            raise ValueError(f"unknown error code {code!r}")
        super().__init__(code)
        self.code = code
        self.values = values

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.code]
