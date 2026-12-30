"""Cuántas búsquedas web quedan en el mes (CLAUDE.md §21, tarea 1; ajuste 1 del 30 dic. 2026)."""

from datetime import date

import pytest

from api.sources import web_usage
from api.sources.tavily import AccountUsage


def test_the_system_count_is_used_when_tavily_does_not_answer():
    s = web_usage.compute(own=30, official=None, default_limit=1000, per_search=3, month=date(2026, 12, 1))
    assert s == {
        "provider": "tavily", "origin": "system", "used": 30, "limit": 1000, "remaining_credits": 970,
        "credits_per_search": 3, "remaining_searches": 323, "month": "2026-12", "resets_on": "2027-01-01",
    }  # fmt: skip


def test_tavily_wins_and_the_credits_spent_since_its_answer_are_added():
    official = web_usage.Official(AccountUsage(used=100, limit=1000), own_at_fetch=40, month=date(2026, 12, 1))
    s = web_usage.compute(own=46, official=official, default_limit=1000, per_search=3, month=date(2026, 12, 1))
    assert (s["origin"], s["used"], s["remaining_credits"], s["remaining_searches"]) == ("tavily", 106, 894, 298)


def test_a_late_official_count_never_hides_what_this_system_spent():
    # Visto con la clave real (30 dic. 2026): 14 créditos gastados y Tavily seguía diciendo 0 minutos después.
    # Si el sistema vuelve a preguntar, el número oficial atrasado no puede borrar lo ya contado.
    official = web_usage.Official(AccountUsage(used=0, limit=1000), own_at_fetch=14, month=date(2026, 12, 1))
    s = web_usage.compute(own=14, official=official, default_limit=1000, per_search=3, month=date(2026, 12, 1))
    assert (s["origin"], s["used"], s["limit"], s["remaining_searches"]) == ("system", 14, 1000, 328)


def test_an_answer_from_tavily_of_another_month_is_not_used():
    official = web_usage.Official(AccountUsage(used=999, limit=1000), own_at_fetch=0, month=date(2026, 11, 1))
    s = web_usage.compute(own=3, official=official, default_limit=1000, per_search=3, month=date(2026, 12, 1))
    assert (s["origin"], s["used"]) == ("system", 3)


def test_without_a_limit_from_tavily_the_configured_one_is_used_and_nothing_goes_below_zero():
    official = web_usage.Official(AccountUsage(used=1200, limit=None), own_at_fetch=0, month=date(2026, 12, 1))
    s = web_usage.compute(own=0, official=official, default_limit=1000, per_search=3, month=date(2026, 12, 1))
    assert (s["limit"], s["remaining_credits"], s["remaining_searches"]) == (1000, 0, 0)


@pytest.mark.parametrize("month, resets", [(date(2026, 12, 1), "2027-01-01"), (date(2027, 2, 1), "2027-03-01")])
def test_the_count_comes_back_on_the_first_of_next_month(month, resets):
    assert web_usage.compute(own=0, official=None, default_limit=1000, per_search=3, month=month)["resets_on"] == resets


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_the_official_usage_is_asked_at_most_once_every_five_minutes():
    """Tavily permite 10 consultas de uso cada 10 minutos: se pide como mucho 2 veces en ese tiempo."""
    calls = []

    def ask():
        calls.append(1)
        return AccountUsage(used=len(calls), limit=1000)

    clock = Clock()
    cache = web_usage.OfficialCache(clock=clock)
    month = date(2026, 12, 1)
    first = cache.get(ask, own=5, month=month)
    assert (first.usage.used, first.own_at_fetch) == (1, 5)
    clock.t += web_usage.MIN_INTERVAL_S - 1
    assert cache.get(ask, own=9, month=month).usage.used == 1  # sin pedir de nuevo
    clock.t += 2
    assert cache.get(ask, own=9, month=month).usage.used == 2
    assert len(calls) == 2


def test_a_failed_official_answer_also_waits_before_asking_again_and_keeps_none():
    calls = []

    def ask():
        calls.append(1)
        return None

    clock = Clock()
    cache = web_usage.OfficialCache(clock=clock)
    assert cache.get(ask, own=0, month=date(2026, 12, 1)) is None
    assert cache.get(ask, own=0, month=date(2026, 12, 1)) is None
    assert len(calls) == 1


def test_a_new_month_asks_again_at_once():
    calls = []

    def ask():
        calls.append(1)
        return AccountUsage(used=0, limit=1000)

    cache = web_usage.OfficialCache(clock=Clock())
    cache.get(ask, own=0, month=date(2026, 12, 1))
    assert cache.get(ask, own=0, month=date(2027, 1, 1)).month == date(2027, 1, 1)
    assert len(calls) == 2
