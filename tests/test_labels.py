"""Sleeper labels (D21): faded & positioned, rising, rare & strong."""

from datetime import date, timedelta

import pytest

from mtg_metalytics import runner
from mtg_metalytics.config import DEFAULT_VARS
from tests.conftest import rows
from tests.reference import ev, replicator

MODELS = [
    "archetype_rules",
    "banlist",
    "int_archetype_status",
    "int_deck_weights",
    "meta_share_monthly",
    "sleeper_score",
]
VARS = {**DEFAULT_VARS, "top_n": 2}
STRONG = ["Faded", "Riser", "Rare", "Mid"]  # 70-30 vs both top decks
PRIOR_WEEKS = ["2026-10-06", "2026-10-13", "2026-10-20", "2026-10-27"]
RECENT_WEEKS = ["2026-11-03", "2026-11-10", "2026-11-17", "2026-11-24"]


def _deck_spec():
    """(date, event, archetype, n). One small event per week, so D19 weights are all 1."""
    spec = [("2026-06-06", "june", "Big A", 50), ("2026-06-06", "june", "Big B", 40)]
    spec += [("2026-06-06", "june", "Faded", 20)]  # Faded peaked at ~18% in June
    for i, d in enumerate(PRIOR_WEEKS + RECENT_WEEKS):
        recent = d in RECENT_WEEKS
        week = [("Big A", 40), ("Big B", 30), ("Faded", 1), ("Rare", 2), ("Weak", 2), ("Mid", 4)]
        week.append(("Riser", 3 if recent else (1 if i == 0 else 0)))
        spec += [(d, f"ev{i}", a, n) for a, n in week if n]
    return spec


def _matrix():
    m = {("Big A", "Big B"): (50, 50, 0), ("Big B", "Big A"): (50, 50, 0)}
    for a in STRONG + ["Weak"]:
        w, l_ = (70, 30) if a in STRONG else (30, 70)
        for top in ["Big A", "Big B"]:
            m[(a, top)] = (w, l_, 0)
            m[(top, a)] = (l_, w, 0)
    return m


@pytest.fixture
def labelled(con):
    vals, i = [], 0
    for d, e, a, n in _deck_spec():
        day = date.fromisoformat(d)
        week = day - timedelta(days=day.weekday())
        for _ in range(n):
            i += 1
            vals.append(
                f"('{e}', 'p{i}', '{a}', timestamp '{d}', date '{week}', 'paper', 'paper', false)"
            )
    con.execute(
        "create table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(vals)
        + ") t(tournament_id, player_key, archetype, start_at, start_week, event_type, platform,"
        " has_banned_card)"
    )
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    mm = ", ".join(
        f"('{a}', '{b}', {w}, {l_}, {d}, {w + l_ + d}, {(w + 0.5 * d) / (w + l_ + d)})"
        for (a, b), (w, l_, d) in _matrix().items()
    )
    con.execute(
        f"create table marts.matchup_matrix as select * from (values {mm})"
        " t(archetype, opponent_archetype, wins, losses, draws, matches, win_rate)"
    )
    return con


def _run(con, **overrides):
    runner.run(con, {**VARS, **overrides}, select=MODELS)
    return {r["archetype"]: r for r in rows(con, "from marts.sleeper_score")}


def test_labels(labelled):
    got = _run(labelled)
    assert {a: r["sleeper_label"] for a, r in got.items()} == {
        "Big A": None,  # top N
        "Big B": None,
        "Faded": "faded & positioned",
        "Riser": "rising",
        "Rare": "rare & strong",
        "Mid": None,  # strong, but ~5% share: not lower tier
        "Weak": None,  # rare, but loses to the top decks
    }
    assert all(r["is_sleeper"] == (r["sleeper_label"] is not None) for r in got.values())


def test_history_and_trend_columns(labelled):
    got = _run(labelled)
    assert str(got["Faded"]["peak_month"]) == "2026-06-01"
    assert got["Faded"]["peak_share"] == pytest.approx(20 / 110)
    assert got["Riser"]["share_growth"] > 1.5
    assert got["Rare"]["share_growth"] == pytest.approx(1.0, rel=0.05)


def test_thresholds_are_vars(labelled):
    # tighter "now" ceiling: Faded (~1.2%) no longer counts as faded; still rare & strong
    got = _run(labelled, faded_now_max=0.01)
    assert got["Faded"]["sleeper_label"] == "rare & strong"
    # looser rare ceiling: Mid (~5%) becomes rare & strong
    got = _run(labelled, rare_max_share=0.06)
    assert got["Mid"]["sleeper_label"] == "rare & strong"


def test_projected_ev_matches_reference(labelled):
    got = _run(labelled)
    total = sum(r["decks"] for r in got.values())
    shares = {a: r["decks"] / total for a, r in got.items()}  # all weights are 1 here
    matrix = {k: ((w + 0.5 * d) / (w + l_ + d), w + l_ + d) for k, (w, l_, d) in _matrix().items()}
    projected = replicator(shares, matrix, 10, VARS["replicator_rounds"])
    top = sorted(projected, key=lambda a: -projected[a])[: VARS["top_n"]]
    for a, r in got.items():
        assert r["projected_share"] == pytest.approx(projected[a])
        assert r["ev_proj_top6"] == pytest.approx(ev(a, projected, matrix, 10, top)), a


def test_report_shows_labels(labelled):
    from mtg_metalytics.report import sleeper_markdown

    _run(labelled)
    md = sleeper_markdown(labelled)
    assert "**FADED (peak 18% Jun)**" in md
    assert "**RISING (x" in md and "**RARE & STRONG**" in md
    # label order: faded, rising, rare
    assert md.index("FADED") < md.index("RISING") < md.index("RARE & STRONG")
