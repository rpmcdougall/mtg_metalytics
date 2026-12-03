"""History window and monthly shares (D21)."""

from datetime import date, timedelta

import pytest

from mtg_metalytics import runner
from mtg_metalytics.config import DEFAULT_VARS
from tests.conftest import rows
from tests.reference import field_weights, weighted_shares

# (date, event, archetype, decks): "Faded" was big in June, is rare in November.
SPEC = [
    ("2026-06-06", "jun1", "Faded", 60),
    ("2026-06-06", "jun1", "Other", 60),
    ("2026-06-13", "jun2", "Other", 30),
    ("2026-11-14", "nov1", "Faded", 2),
    ("2026-11-14", "nov1", "Other", 98),
    ("2026-11-21", "nov2", "Other", 40),
    ("2025-10-01", "old", "Faded", 50),  # outside the 365-day history window
]
VARS = {**DEFAULT_VARS, "min_month_decks": 100}


def _week(d: str) -> str:
    day = date.fromisoformat(d)
    return str(day - timedelta(days=day.weekday()))


@pytest.fixture
def hist(con):
    vals, i = [], 0
    for d, e, a, n in SPEC:
        for _ in range(n):
            i += 1
            vals.append(
                f"('{e}', 'p{i}', '{a}', timestamp '{d}', date_trunc('week', date '{d}')::date,"
                " 'paper', 'paper', false)"
            )
    con.execute(
        "create table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(vals)
        + ") t(tournament_id, player_key, archetype, start_at, start_week, event_type, platform,"
        " has_banned_card)"
    )
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-21' as start_at"
    )
    runner.run(con, VARS, select=["int_deck_weights", "meta_share_monthly"])
    return con


def test_history_window_and_field_flag(hist):
    got = dict(
        hist.execute(
            "select in_field_window, count(*) from intermediate.int_deck_weights"
            " where scope = 'paper' group by 1"
        ).fetchall()
    )
    # June decks are history only; November decks are the current field; 2025 is out entirely
    assert got == {False: 150, True: 140}


def test_monthly_shares_match_reference(hist):
    got = {
        (str(r["month"]), r["archetype"]): r
        for r in rows(hist, "from marts.meta_share_monthly where platform = 'paper'")
    }
    for month, prefix in [("2026-06-01", "2026-06"), ("2026-11-01", "2026-11")]:
        decks = [(_week(d), e, a) for d, e, a, n in SPEC if d.startswith(prefix) for _ in range(n)]
        caps = DEFAULT_VARS["field_event_cap"], DEFAULT_VARS["field_week_cap"]
        expected = weighted_shares(decks, field_weights(decks, *caps))
        for a, share in expected.items():
            assert got[(month, a)]["share"] == pytest.approx(share), (month, a)
    assert got[("2026-06-01", "Faded")]["share"] == pytest.approx(0.4)
    assert got[("2026-11-01", "Faded")]["share"] == pytest.approx(2 / 140)


def test_month_reliability(hist):
    rel = {
        str(m): r
        for m, r in hist.execute(
            "select distinct month, is_reliable from marts.meta_share_monthly"
            " where platform = 'paper'"
        ).fetchall()
    }
    assert rel == {"2026-06-01": True, "2026-11-01": True}
    runner.run(hist, {**VARS, "min_month_decks": 145}, select=["meta_share_monthly"])
    rel = dict(
        hist.execute(
            "select distinct month::varchar, is_reliable from marts.meta_share_monthly"
            " where platform = 'paper'"
        ).fetchall()
    )
    assert rel == {"2026-06-01": True, "2026-11-01": False}  # 150 vs 140 decks


def test_sleeper_field_ignores_history(hist):
    hist.execute(
        "create table marts.matchup_matrix (archetype varchar, opponent_archetype varchar,"
        " wins int, losses int, draws int, matches int, win_rate double)"
    )
    runner.run(
        hist,
        VARS,
        select=["archetype_rules", "banlist", "int_archetype_status", "sleeper_score"],
    )
    got = dict(hist.execute("select archetype, decks from marts.sleeper_score").fetchall())
    assert got == {"Faded": 2, "Other": 138}
