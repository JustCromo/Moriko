"""Testi per l'utente: un file JSON per lingua, nessun testo nel codice."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources

FALLBACK = "en"     # testo mancante in una lingua: inglese


@lru_cache(maxsize=None)
def load(lang: str) -> dict[str, str]:
    text = resources.files("moriko.i18n").joinpath(f"{lang}.json").read_text(encoding="utf-8")
    return json.loads(text)


class Texts:
    def __init__(self, lang: str) -> None:
        if lang == "auto":                       # la lingua del sistema
            from ..config import system_language
            lang = system_language()
        self.lang = lang
        self._t = load(lang)
        self._fallback = load(FALLBACK)

    def __call__(self, key: str, /, **values: object) -> str:
        text = self._t.get(key) or self._fallback.get(key) or key
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return text
