"""Finish points, power and SD tiers (D28): int_deck_points, meta_power, meta_tiers."""

import statistics

import pytest

from tests import reference as ref
from tests.conftest import FIXTURE_VARS, dbt_run, rows

VARS = {**FIXTURE_VARS, "history_window_days": 365, "include_leagues": 0}

# tournament_id: (platform, event_type, name, player_count, date)
EVENTS = {
    "c1": ("mtgo", "challenge", "Modern Challenge 32", 32, "2026-11-07"),
    "c2": ("mtgo", "challenge", "Modern Challenge 64", 250, "2026-11-14"),  # +1 bonus
    "c3": ("mtgo", "showcase", "Modern Showcase", 450, "2026-11-21"),  # +2 bonus
    "pr": ("mtgo", "preliminary", "Modern Preliminary", 40, "2026-11-08"),
    "lg": ("mtgo", "league", "Modern League", 30, "2026-11-09"),
    "p1": ("paper", "paper", "Local RCQ", 30, "2026-11-15"),
    "p2": ("paper", "paper", "Regional Championship", 600, "2026-11-22"),
    "pt": ("paper", "paper", "Pro Tour Lorwyn", 200, "2026-11-28"),
    "old": ("mtgo", "challenge", "Modern Challenge 32", 32, "2025-06-01"),  # out of window
}

# (tournament_id, player, archetype, standing, wins)
DECKS = [
    ("c1", "a", "Aggro", 1, 7),
    ("c1", "b", "Aggro", 9, 5),
    ("c1", "c", "Control", 17, 4),
    ("c1", "d", "Combo", 33, 3),  # outside the top 32: 0
    ("c1", "u", "Unknown", 5, 6),
    ("c2", "a", "Aggro", 4, 6),
    ("c2", "c", "Control", 20, 4),
    ("c3", "c", "Control", 8, 8),
    ("pr", "a", "Aggro", None, 5),
    ("pr", "b", "Combo", None, 4),
    ("pr", "c", "Control", None, 2),  # 2 wins: 0
    ("lg", "a", "Aggro", None, 5),  # League: 0 by default
    ("p1", "a", "Aggro", 3, 4),
    ("p1", "b", "Combo", 9, 3),  # paper outside the top 8: 0
    ("p2", "c", "Control", 8, 9),
    ("pt", "b", "Combo", 1, 12),
    ("old", "a", "Aggro", 1, 7),
]


def _tables(con, decks=DECKS):
    con.execute("create schema if not exists intermediate")
    con.execute(
        "create or replace table intermediate.int_tournaments as select * from (values "
        + ", ".join(
            f"('{t}', '{p}', '{e}', '{n}', {c}, timestamp '{d}')"
            for t, (p, e, n, c, d) in EVENTS.items()
        )
        + ") t(tournament_id, platform, event_type, tournament_name, player_count, start_at)"
    )
    std = lambda s: "null" if s is None else str(s)  # noqa: E731
    con.execute(
        "create or replace table intermediate.int_standings as select * from (values "
        + ", ".join(f"('{t}', '{p}', {std(s)}, {w})" for t, p, _, s, w in decks)
        + ") t(tournament_id, player_key, standing, wins)"
    )
    con.execute(
        "create or replace table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(
            f"('{t}', '{p}', '{a}', '{EVENTS[t][0]}', '{EVENTS[t][1]}', "
            f"timestamp '{EVENTS[t][4]}', {std(s)})"
            for t, p, a, s, _ in decks
        )
        + ") t(tournament_id, player_key, archetype, platform, event_type, start_at, standing)"
    )


def _want_points(include_leagues=False):
    out = {}
    for t, p, _, s, w in DECKS:
        plat, etype, name, n, _ = EVENTS[t]
        out[(t, p)] = ref.finish_points(
            plat, etype, s, w, n, "pro tour" in name.lower(), include_leagues
        )
    return out


@pytest.mark.parametrize("include_leagues", [0, 1])
def test_finish_points_match_reference(con, include_leagues):
    _tables(con)
    dbt_run(con, {**VARS, "include_leagues": include_leagues}, select=["int_deck_points"])
    got = {
        (r["tournament_id"], r["player_key"]): r["points"]
        for r in rows(con, "from intermediate.int_deck_points")
    }
    assert got == _want_points(bool(include_leagues))
    assert got[("c2", "a")] == 4 and got[("c3", "c")] == 5  # size bonuses
    assert got[("pt", "b")] == 5 and got[("p2", "c")] == 4  # Pro Tour, 512+ paper
    assert got[("pr", "a")] == 3 and got[("lg", "a")] == include_leagues


def test_meta_power_month_matches_reference(con):
    _tables(con)
    dbt_run(con, VARS, select=["int_deck_points", "meta_power", "meta_tiers"])
    points = _want_points()
    got = {
        (r["platform"], r["archetype"]): r
        for r in rows(
            con,
            "from marts.meta_power where period_grain = 'month' and period_start = '2026-11-01'",
        )
    }
    for platform in ("mtgo", "paper"):
        scoring = [
            (a, points[(t, p)])
            for t, p, a, *_ in DECKS
            if EVENTS[t][0] == platform and points[(t, p)] > 0 and t != "old"
        ]
        total_pop, total_pow = len(scoring), sum(x for _, x in scoring)
        archetypes = {a for a, _ in scoring}
        pops = {a: sum(1 for b, _ in scoring if b == a) for a in archetypes}
        pows = {a: sum(x for b, x in scoring if b == a) for a in archetypes}
        named = {a for a in archetypes if a != "Unknown"}
        pop_t = ref.sd_tiers({a: pops[a] for a in named})
        pow_t = ref.sd_tiers({a: pows[a] for a in named})
        assert {a for p, a in got if p == platform} == archetypes
        for a in archetypes:
            r = got[(platform, a)]
            assert (r["population"], r["power"]) == (pops[a], pows[a]), (platform, a)
            assert r["share"] == pytest.approx(pops[a] / total_pop)
            assert r["avg_points"] == pytest.approx(pows[a] / pops[a])
            assert r["baseline"] == pytest.approx(total_pow / total_pop)
            assert r["outperform"] == pytest.approx(pows[a] / pops[a] - total_pow / total_pop)
            assert r["pop_tier"] == pop_t.get(a), (platform, a)
            assert r["power_tier"] == pow_t.get(a), (platform, a)
    assert got[("mtgo", "Unknown")]["pop_tier"] is None

    tiers = {
        r["archetype"]: r
        for r in rows(
            con,
            "from marts.meta_tiers where period_grain = 'month' and period_start = '2026-11-01'",
        )
    }
    assert "Unknown" not in tiers
    for a, r in tiers.items():
        four = [
            got.get(("mtgo", a), {}).get("pop_tier"),
            got.get(("mtgo", a), {}).get("power_tier"),
            got.get(("paper", a), {}).get("pop_tier"),
            got.get(("paper", a), {}).get("power_tier"),
        ]
        assert r["composite_tier"] == pytest.approx(ref.composite_tier(four)), a


def test_meta_power_weeks_partition_the_month(con):
    _tables(con)
    dbt_run(con, VARS, select=["int_deck_points", "meta_power"])
    weekly = con.execute(
        "select platform, archetype, sum(population), sum(power) from marts.meta_power"
        " where period_grain = 'week' group by all order by all"
    ).fetchall()
    monthly = con.execute(
        "select platform, archetype, sum(population), sum(power) from marts.meta_power"
        " where period_grain = 'month' group by all order by all"
    ).fetchall()
    assert weekly == monthly  # every scoring result lands in one week and one month


def test_sd_tiers_reference():
    # Quiet Speculation's November 2026 worked examples: mean 12.37 -> 13, SD 23.66 -> 24,
    # 21.78 -> 22, 43.79 -> 44, 4.81 -> 5, 6.71 -> 7, 9.90 -> 10; below .20 rounds down
    for x, want in [(12.37, 13), (23.66, 24), (21.78, 22), (43.79, 44), (4.81, 5), (6.71, 7)]:
        assert ref.qs_round(x) == want
    assert ref.qs_round(9.90) == 10 and ref.qs_round(12.1) == 12 and ref.qs_round(12.25) == 13
    values = {"a": 40, "b": 20, "c": 12, "d": 10, "e": 5, "f": 3, "g": 1}
    assert statistics.fmean(values.values()) == 13  # start 13
    assert ref.qs_round(statistics.stdev(values.values())) == 14  # 13.52 -> step 14
    # tier 3: 13..27, tier 2: 28..42, tier 1: 43+
    assert ref.sd_tiers(values) == {
        "a": 2,
        "b": 3,
        "c": None,
        "d": None,
        "e": None,
        "f": None,
        "g": None,
    }
    # one clear outlier: mean 22.86 -> 23, SD 34.0 -> 34, tier 1 from 23 + 68 + 2 = 93
    outlier = {"a": 100, **{k: 10 for k in "bcdefg"}}
    assert ref.sd_tiers(outlier) == {"a": 1, **{k: None for k in "bcdefg"}}
    assert ref.composite_tier([1, None, 3, None]) == pytest.approx(3.0)
