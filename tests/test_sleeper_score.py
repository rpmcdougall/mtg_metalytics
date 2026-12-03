import pytest

from mtg_metalytics.config import DEFAULT_VARS
from tests.conftest import FIXTURE_VARS, create_matchup_matrix, dbt_run, rows
from tests.reference import effective_wr, ev, ev_se, replicator

# A toy meta + Unknown. "Sleeper" is rare but crushes the two big decks with plenty of data;
# "Lucky" looks even better (7-3 twice) but on only 10 matches each, so its band is wide.
DECKS = {"Big A": 40, "Big B": 30, "Mid C": 15, "Sleeper": 2, "Lucky": 2, "Unknown": 10}
# (archetype, opponent): (wins, losses, draws) from the first seat; the other seat is mirrored
MATCHUPS = {
    ("Big A", "Big B"): (100, 80, 20),
    ("Big A", "Mid C"): (38, 42, 0),
    ("Big A", "Sleeper"): (14, 26, 0),
    ("Big B", "Mid C"): (31, 29, 0),
    ("Big B", "Sleeper"): (12, 18, 0),
    ("Mid C", "Sleeper"): (2, 2, 0),  # below min_matches -> treated as 0.5
    ("Lucky", "Big A"): (7, 3, 0),
    ("Lucky", "Big B"): (7, 3, 0),
}


def _counts():
    full = {}
    for (a, b), (w, l_, d) in MATCHUPS.items():
        full[(a, b)] = (w, l_, d)
        full[(b, a)] = (l_, w, d)
    return full


VARS = {
    **DEFAULT_VARS,
    "min_matches": 10,
    "top_n": 2,
    "replicator_rounds": 3,
    "shrinkage_k": 0,  # these tests pin the D07/D18 math; shrinkage is tested in test_shrinkage
}
SLEEPER_MODELS = [
    "archetype_rules",
    "banlist",
    "int_archetype_status",
    "int_deck_weights",
    "meta_share_monthly",
    "sleeper_score",
]


def _matrix():
    return {k: ((w + 0.5 * d) / (w + l_ + d), w + l_ + d) for k, (w, l_, d) in _counts().items()}


@pytest.fixture
def sleeper(con):
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    # one event, one week, 105 decks: both D19 caps are inactive, so shares = deck counts
    deck_rows = ", ".join(
        f"('t', '{a}-{i}', '{a}', timestamp '2026-11-30', date '2026-11-30',"
        " 'paper', 'paper', false)"
        for a, n in DECKS.items()
        for i in range(n)
    )
    con.execute(
        f"create table intermediate.int_deck_archetypes as select * from (values {deck_rows}) "
        "t(tournament_id, player_key, archetype, start_at, start_week, event_type, platform,"
        " has_banned_card)"
    )
    create_matchup_matrix(con, _counts())
    dbt_run(con, VARS, select=SLEEPER_MODELS)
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
    dbt_run(con, {**VARS, "min_matches": 10_000}, select=SLEEPER_MODELS)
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
    # 1-3 matches per pairing: the point estimate looks like a sleeper, the band says "can't tell"
    assert got["Izzet Prowess"]["ev_top6"] >= 0.52
    assert got["Izzet Prowess"]["ev_top6_lb"] <= 0.5
    assert not any(r["is_sleeper"] for r in got.values())
    dbt_run(
        built, {**FIXTURE_VARS, "confidence_z": 0, "rare_max_share": 1}, select=["sleeper_score"]
    )
    got = {r["archetype"]: r for r in rows(built, "from marts.sleeper_score")}
    # point estimates only (z = 0); the tiny fixture has no "rare" decks, so the share cap is lifted
    assert got["Izzet Prowess"]["is_sleeper"]
    assert got["Izzet Prowess"]["sleeper_label"] == "rare & strong"


def test_meta_share_sums_to_one_per_week(built):
    weeks = rows(built, "select start_week, sum(share) s from marts.meta_share group by 1")
    assert len(weeks) == 2
    assert all(w["s"] == pytest.approx(1.0) for w in weeks)


def test_markdown_report_has_attribution(built):
    from mtg_metalytics.report import sleeper_markdown

    dbt_run(
        built, {**FIXTURE_VARS, "confidence_z": 0, "rare_max_share": 1}, select=["sleeper_score"]
    )
    md = sleeper_markdown(built)
    assert "| Izzet Prowess |" in md and "**RARE & STRONG**" in md
    assert "Data provided by TopDeck.gg" in md
    assert "(field: paper;" in md
    assert "EV top-N (95% CI)" in md
    dbt_run(built, FIXTURE_VARS, select=["sleeper_score"])  # default z -> bands rendered
    assert "% (" in sleeper_markdown(built)


TOP = ["Big A", "Big B"]


def _shares():
    total = sum(DECKS.values())
    return {a: n / total for a, n in DECKS.items()}


def test_name_status_flows_to_mart_and_report(built):
    """D25: sleeper_score.name_status comes from the seed via int_archetype_status; the report
    marks likely names with '?'."""
    from mtg_metalytics.report import LIKELY_NOTE, sleeper_markdown

    got = dict(built.execute("select archetype, name_status from marts.sleeper_score").fetchall())
    status = dict(
        built.execute(
            "select archetype, name_status from intermediate.int_archetype_status"
        ).fetchall()
    )
    assert got["Unknown"] is None
    assert {a: s for a, s in got.items() if a != "Unknown"} == {
        a: status[a] for a in got if a != "Unknown"
    }
    assert set(got.values()) == {"confirmed", None}  # fixture archetypes are all confirmed
    built.execute(
        "update intermediate.int_archetype_status set name_status = 'likely'"
        " where archetype = 'Izzet Prowess'"
    )
    dbt_run(built, {**FIXTURE_VARS, "rare_max_share": 1}, select=["sleeper_score"])
    md = sleeper_markdown(built)
    assert "| Izzet Prowess? |" in md and "| Boros Energy |" in md
    assert LIKELY_NOTE in md


def test_ev_top6_se_matches_reference(sleeper):
    for a in DECKS:
        expected = ev_se(a, _shares(), _counts(), 10, TOP)
        assert sleeper[a]["ev_top6_se"] == pytest.approx(expected), a
        z = 1.96
        assert sleeper[a]["ev_top6_lb"] == pytest.approx(sleeper[a]["ev_top6"] - z * expected)
        assert sleeper[a]["ev_top6_ub"] == pytest.approx(sleeper[a]["ev_top6"] + z * expected)


def test_draws_shrink_variance(sleeper):
    # 100-80-20 has lower variance than the same win rate with no draws (110-90-0)
    from tests.reference import winrate_var

    assert winrate_var(100, 80, 20) < winrate_var(110, 90, 0)


def test_unknown_and_fallback_pairs_have_no_variance(sleeper):
    assert sleeper["Unknown"]["ev_top6_se"] == pytest.approx(0.0)
    assert sleeper["Mid C"]["ev_top6_se"] > 0  # Mid C does have data vs Big A / Big B


def test_lucky_point_estimate_is_not_enough(sleeper):
    lucky, real = sleeper["Lucky"], sleeper["Sleeper"]
    assert lucky["ev_top6"] > real["ev_top6"]  # better point estimate...
    assert lucky["ev_top6_lb"] <= 0.5 < real["ev_top6_lb"]  # ...but its band includes 50%
    assert not lucky["is_sleeper"] and real["is_sleeper"]


def test_confidence_z_var(con, sleeper):
    dbt_run(con, {**VARS, "confidence_z": 1.0}, select=SLEEPER_MODELS)
    narrow = {r["archetype"]: r for r in rows(con, "from marts.sleeper_score")}
    assert narrow["Lucky"]["ev_top6_lb"] > sleeper["Lucky"]["ev_top6_lb"]
    assert narrow["Lucky"]["is_sleeper"]  # with ~68% bands Lucky clears 50%


def test_band_formatting():
    from mtg_metalytics.report import band

    assert band(0.56, 0.531, 0.589) == "56.0% (53.1-58.9)"
    assert band(0.5, 0.5, 0.5) == "50.0%"  # no variance -> no band
    assert band(None, None, None) == "-"
