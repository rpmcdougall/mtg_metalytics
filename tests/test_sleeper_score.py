import pytest

from mtg_metalytics import runner
from mtg_metalytics.config import DEFAULT_VARS
from tests.conftest import rows
from tests.reference import effective_wr, ev, replicator

# A 4-deck toy meta + Unknown. "Sleeper" is rare but crushes the two big decks.
DECKS = {"Big A": 40, "Big B": 30, "Mid C": 15, "Sleeper": 5, "Unknown": 10}
# (archetype, opponent): (win_rate, matches) -- one side given, the other is 1 - wr
MATCHUPS = {
    ("Big A", "Big B"): (0.55, 200),
    ("Big A", "Mid C"): (0.48, 80),
    ("Big A", "Sleeper"): (0.35, 40),
    ("Big B", "Mid C"): (0.52, 60),
    ("Big B", "Sleeper"): (0.40, 30),
    ("Mid C", "Sleeper"): (0.50, 4),  # below min_matches -> treated as 0.5
}
VARS = {**DEFAULT_VARS, "min_matches": 10, "top_n": 2, "replicator_rounds": 3}


def _matrix():
    full = {}
    for (a, b), (wr, n) in MATCHUPS.items():
        full[(a, b)] = (wr, n)
        full[(b, a)] = (1 - wr, n)
    return full


@pytest.fixture
def sleeper(con):
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    deck_rows = ", ".join(
        f"('{a}', timestamp '2026-11-30', 'paper', 'paper')"
        for a, n in DECKS.items()
        for _ in range(n)
    )
    con.execute(
        f"create table intermediate.int_deck_archetypes as select * from (values {deck_rows}) "
        "t(archetype, start_at, event_type, platform)"
    )
    mm_rows = ", ".join(f"('{a}', '{b}', {wr}, {n})" for (a, b), (wr, n) in _matrix().items())
    con.execute(
        f"create table marts.matchup_matrix as select * from (values {mm_rows}) "
        "t(archetype, opponent_archetype, win_rate, matches)"
    )
    runner.run(con, VARS, select=["sleeper_score"])
    return {r["archetype"]: r for r in rows(con, "from marts.sleeper_score")}


def test_shares_and_top_n(sleeper):
    total = sum(DECKS.values())
    for a, n in DECKS.items():
        assert sleeper[a]["share"] == pytest.approx(n / total)
    assert {a for a, r in sleeper.items() if r["is_top_n"]} == {"Big A", "Big B"}
    # Unknown is never top-N even when large
    assert not sleeper["Unknown"]["is_top_n"]


def test_ev_matches_reference(sleeper):
    total = sum(DECKS.values())
    shares = {a: n / total for a, n in DECKS.items()}
    matrix = _matrix()
    for a in DECKS:
        assert sleeper[a]["ev_field"] == pytest.approx(ev(a, shares, matrix, 10))
        assert sleeper[a]["ev_top6"] == pytest.approx(ev(a, shares, matrix, 10, ["Big A", "Big B"]))
    assert sleeper["Unknown"]["ev_field"] == pytest.approx(0.5)


def test_thin_matchups_fall_back_to_half(sleeper):
    matrix = _matrix()
    assert effective_wr("Mid C", "Sleeper", matrix, 10) == 0.5
    # Sleeper vs field: Mid C (4 matches) and Unknown are not covered
    total_non_mirror = sum(n for a, n in DECKS.items() if a != "Sleeper")
    covered = DECKS["Big A"] + DECKS["Big B"]
    assert sleeper["Sleeper"]["coverage"] == pytest.approx(covered / total_non_mirror)
    assert sleeper["Sleeper"]["coverage_top6"] == pytest.approx(1.0)


def test_min_matches_var_is_respected(con, sleeper):
    # raising min_matches past every sample -> everything is a coin flip
    runner.run(con, {**VARS, "min_matches": 10_000}, select=["sleeper_score"])
    for r in rows(con, "from marts.sleeper_score"):
        assert r["ev_field"] == pytest.approx(0.5)
        assert r["coverage"] == pytest.approx(0.0)


def test_replicator_projection_matches_reference(sleeper):
    total = sum(DECKS.values())
    shares = {a: n / total for a, n in DECKS.items()}
    projected = replicator(shares, _matrix(), 10, rounds=3)
    for a in DECKS:
        assert sleeper[a]["projected_share"] == pytest.approx(projected[a])
        assert sleeper[a]["share_delta"] == pytest.approx(projected[a] - shares[a])
    assert sum(r["projected_share"] for r in sleeper.values()) == pytest.approx(1.0)
    # a deck that beats the field grows
    assert sleeper["Sleeper"]["projected_share"] > sleeper["Sleeper"]["share"]


def test_sleeper_flag(sleeper):
    assert sleeper["Sleeper"]["is_sleeper"]
    assert sleeper["Sleeper"]["sleeper_score"] == pytest.approx(sleeper["Sleeper"]["ev_top6"] - 0.5)
    assert not sleeper["Big A"]["is_sleeper"]  # top-N decks are never sleepers
    assert not sleeper["Unknown"]["is_sleeper"]
    assert [a for a, r in sleeper.items() if r["is_sleeper"]] == ["Sleeper"]


def test_fixture_end_to_end(built):
    got = {r["archetype"]: r for r in rows(built, "from marts.sleeper_score")}
    assert sum(r["share"] for r in got.values()) == pytest.approx(1.0)
    assert sum(r["projected_share"] for r in got.values()) == pytest.approx(1.0)
    assert got["Izzet Prowess"]["is_sleeper"]


def test_meta_share_sums_to_one_per_week(built):
    weeks = rows(built, "select start_week, sum(share) s from marts.meta_share group by 1")
    assert len(weeks) == 2
    assert all(w["s"] == pytest.approx(1.0) for w in weeks)


def test_markdown_report_has_attribution(built):
    from mtg_metalytics.report import sleeper_markdown

    md = sleeper_markdown(built)
    assert "| Izzet Prowess |" in md and "**SLEEPER**" in md
    assert "Data provided by TopDeck.gg" in md
    assert "(field: paper;" in md
