"""Matchup shrinkage toward 50% (D22)."""

import pytest

from mtg_metalytics import runner
from mtg_metalytics.config import DEFAULT_VARS
from tests.conftest import FIXTURE_VARS, create_matchup_matrix, rows
from tests.reference import empirical_k, ev, shrink

# (archetype, opponent): (wins, losses, draws) from the first seat; mirrored below
PAIRS = {
    ("A", "B"): (130, 70, 10),  # well sampled, A clearly better
    ("A", "C"): (60, 40, 0),
    ("B", "C"): (45, 55, 0),
    ("A", "D"): (7, 3, 0),  # thin: should move a lot toward 50%
}


def _mirrored(pairs):
    out = {}
    for (a, b), (w, l_, d) in pairs.items():
        out[(a, b)] = (w, l_, d)
        out[(b, a)] = (l_, w, d)
    return out


def _load_matches(con, pairs):
    vals = []
    for (a, b), (w, l_, d) in _mirrored(pairs).items():
        for res, n in (("W", w), ("L", l_), ("D", d)):
            vals += [f"(timestamp '2026-11-30', '{a}', '{b}', '{res}')"] * n
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    con.execute(
        "create table intermediate.int_archetype_matches as select * from (values "
        + ", ".join(vals)
        + ") t(start_at, archetype, opponent_archetype, result)"
    )


def _matrix(con, **vars_):
    runner.run(con, {**FIXTURE_VARS, "shrinkage_k": -1, **vars_}, select=["matchup_matrix"])
    return {
        (r["archetype"], r["opponent_archetype"]): r for r in rows(con, "from marts.matchup_matrix")
    }


def test_fixed_k_matches_reference(con):
    _load_matches(con, PAIRS)
    mm = _matrix(con, shrinkage_k=20)
    for key, (w, l_, d) in _mirrored(PAIRS).items():
        mean, var = shrink(w, l_, d, 20)
        assert mm[key]["prior_k"] == 20
        assert mm[key]["win_rate_shrunk"] == pytest.approx(mean)
        assert mm[key]["win_rate_shrunk_var"] == pytest.approx(var)
    # the thin matchup moves much further toward 50% than the well-sampled one
    thin, thick = mm[("A", "D")], mm[("A", "B")]
    assert thin["win_rate"] - thin["win_rate_shrunk"] > thick["win_rate"] - thick["win_rate_shrunk"]


def test_empirical_k_matches_reference(con):
    _load_matches(con, PAIRS)
    mm = _matrix(con)  # default shrinkage_k = -1 -> estimate
    expected = empirical_k(_mirrored(PAIRS).values())
    assert all(r["prior_k"] == pytest.approx(expected) for r in mm.values())


def test_k_clamped_and_fallback(con):
    # every well-sampled matchup exactly 50%: no real spread -> k clamps to the max
    _load_matches(con, {("A", "B"): (50, 50, 0), ("A", "C"): (5, 5, 0)})
    assert _matrix(con)[("A", "B")]["prior_k"] == pytest.approx(500)


def test_k_fallback_without_enough_data(con):
    _load_matches(con, {("A", "B"): (5, 3, 0)})  # no pair reaches 10 matches
    assert _matrix(con)[("A", "B")]["prior_k"] == pytest.approx(
        DEFAULT_VARS["shrinkage_k_fallback"]
    )


def test_k_zero_is_a_no_op(con):
    _load_matches(con, PAIRS)
    for r in _matrix(con, shrinkage_k=0).values():
        assert r["win_rate_shrunk"] == pytest.approx(r["win_rate"])


# --- sleeper_score with shrinkage ---------------------------------------------------------
DECKS = {"Big A": 40, "Big B": 30, "Thin": 2, "NoData": 2}
SLEEPER_MODELS = [
    "archetype_rules",
    "banlist",
    "int_archetype_status",
    "int_deck_weights",
    "meta_share_monthly",
    "sleeper_score",
]


@pytest.fixture
def field(con):
    vals = [
        f"('t', '{a}{i}', '{a}', timestamp '2026-11-30', date '2026-11-30', 'paper', 'paper',"
        " false)"
        for a, n in DECKS.items()
        for i in range(n)
    ]
    con.execute(
        "create table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(vals)
        + ") t(tournament_id, player_key, archetype, start_at, start_week, event_type, platform,"
        " has_banned_card)"
    )
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    return con


COUNTS = _mirrored(
    {("Big A", "Big B"): (100, 100, 0), ("Thin", "Big A"): (7, 3, 0), ("Thin", "Big B"): (7, 3, 0)}
)


def _sleeper(con, k):
    create_matchup_matrix(con, COUNTS, k=k)
    runner.run(con, {**DEFAULT_VARS, "top_n": 2, "shrinkage_k": k}, select=SLEEPER_MODELS)
    return {r["archetype"]: r for r in rows(con, "from marts.sleeper_score")}


def test_sleeper_ev_uses_shrunk_rates(field):
    k = 20
    got = _sleeper(field, k)
    total = sum(DECKS.values())
    shares = {a: n / total for a, n in DECKS.items()}
    matrix = {key: (shrink(*wld, k)[0], 10_000) for key, wld in COUNTS.items()}
    expected = ev("Thin", shares, matrix, 10, ["Big A", "Big B"])
    assert got["Thin"]["ev_top6"] == pytest.approx(expected)
    assert got["Thin"]["ev_top6"] < 0.7  # 7-3 is no longer taken at face value


def test_no_data_pair_carries_prior_uncertainty(field):
    k = 20
    got = _sleeper(field, k)
    # NoData has no matchups at all: EV is 50%, but now with the prior's uncertainty, not zero
    assert got["NoData"]["ev_top6"] == pytest.approx(0.5)
    w_a, w_b = 40 / 70, 30 / 70
    prior_var = 1 / (4 * (k + 1))
    assert got["NoData"]["ev_top6_se"] == pytest.approx(((w_a**2 + w_b**2) * prior_var) ** 0.5)
    # ...whereas without shrinkage it would claim zero uncertainty (the D18 limitation)
    assert _sleeper(field, 0)["NoData"]["ev_top6_se"] == pytest.approx(0.0)
