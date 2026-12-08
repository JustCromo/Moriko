"""Il calendario del bosco: quattro stagioni inventate che si danno il cambio da sole.

Non segue il calendario vero (né l'emisfero): ogni stagione dura `seasons.days` giorni,
contati a mezzanotte locale da una data fissa, così app, palco e terminale sono d'accordo.
"""

from __future__ import annotations

from datetime import date

SEASONS = ("spring", "summer", "autumn", "winter")
EPOCH = date(2026, 1, 5).toordinal()     # un lunedì qualunque: inizio di una primavera
EMOJI = {"spring": "🌸", "summer": "☀️", "autumn": "🍂", "winter": "❄️"}


def season_at(day: date, days: int) -> tuple[str, int]:
    """(stagione, giorni che mancano al cambio, oggi compreso) per un giorno locale."""
    days = max(1, int(days))
    n = day.toordinal() - EPOCH
    return SEASONS[(n // days) % len(SEASONS)], days - n % days
