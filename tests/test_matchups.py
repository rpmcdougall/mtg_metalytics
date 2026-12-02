import pytest

from mtg_metalytics import runner
from tests.conftest import FIXTURE_VARS, rows
from tests.reference import wilson_lower_bound


def test_fixture_matrix(built):
    mm = {
        (r["archetype"], r["opponent_archetype"]): r
        for r in rows(built, "from marts.matchup_matrix")
    }
    be_ip = mm[("Boros Energy", "Izzet Prowess")]
    assert (be_ip["wins"], be_ip["losses"], be_ip["draws"], be_ip["matches"]) == (2, 1, 0, 3)
    assert be_ip["win_rate"] == pytest.approx(2 / 3)
    draw = mm[("Amulet Titan", "Eldrazi Tron")]
    assert (draw["draws"], draw["win_rate"]) == (1, 0.5)
    # no mirrors, no Unknown
    assert not [k for k in mm if k[0] == k[1] or "Unknown" in k]


def test_matrix_is_symmetric(built):
    mm = {
        (r["archetype"], r["opponent_archetype"]): r
        for r in rows(built, "from marts.matchup_matrix")
    }
    for (a, b), r in mm.items():
        other = mm[(b, a)]
        assert r["matches"] == other["matches"]
        assert r["wins"] == other["losses"] and r["draws"] == other["draws"]
        assert r["win_rate"] == pytest.approx(1 - other["win_rate"])


def _matches_table(con, results):
    """results: list of (archetype, opponent, 'W'|'L'|'D') from the first archetype's seat."""
    values = []
    for a, b, res in results:
        flip = {"W": "L", "L": "W", "D": "D"}[res]
        values += [f"('{a}', '{b}', '{res}')", f"('{b}', '{a}', '{flip}')"]
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    con.execute(
        "create table intermediate.int_archetype_matches as "
        "select timestamp '2026-11-30' as start_at, * from (values "
        + ", ".join(values)
        + ") t(archetype, opponent_archetype, result)"
    )


@pytest.mark.parametrize(
    ("wins", "losses", "draws"),
    [(6, 4, 0), (1, 0, 0), (0, 5, 0), (30, 20, 10), (55, 45, 0)],
)
def test_wilson_lower_bound_matches_reference(con, wins, losses, draws):
    _matches_table(
        con,
        [("A", "B", "W")] * wins + [("A", "B", "L")] * losses + [("A", "B", "D")] * draws,
    )
    runner.run(con, FIXTURE_VARS, select=["matchup_matrix"])
    r = rows(con, "from marts.matchup_matrix where archetype = 'A'")[0]
    n = wins + losses + draws
    p = (wins + 0.5 * draws) / n
    assert r["matches"] == n
    assert r["win_rate"] == pytest.approx(p)
    assert r["win_rate_lb"] == pytest.approx(wilson_lower_bound(p, n))
    assert 0 <= r["win_rate_lb"] <= r["win_rate"]


def test_known_wilson_value():
    # 6/10 -> Wilson 95% lower bound 0.3127 (textbook value)
    assert wilson_lower_bound(0.6, 10) == pytest.approx(0.3127, abs=1e-4)


def test_matrix_window_excludes_old_matches(con):
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    con.execute("""
        create table intermediate.int_archetype_matches as select * from (values
            (timestamp '2026-11-30', 'A', 'B', 'W'), (timestamp '2026-11-30', 'B', 'A', 'L'),
            (timestamp '2026-06-01', 'A', 'B', 'L'), (timestamp '2026-06-01', 'B', 'A', 'W')
        ) t(start_at, archetype, opponent_archetype, result)
    """)
    runner.run(con, {**FIXTURE_VARS, "matchup_window_days": 60}, select=["matchup_matrix"])
    r = rows(con, "from marts.matchup_matrix where archetype = 'A'")[0]
    assert (r["wins"], r["losses"]) == (1, 0)


def test_default_matchup_window_is_longer_than_field(con):
    # a match 152 days before the latest event: inside the 180-day matchup window (D20)
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-30' as start_at"
    )
    con.execute("""
        create table intermediate.int_archetype_matches as select * from (values
            (timestamp '2026-11-30', 'A', 'B', 'W'), (timestamp '2026-11-30', 'B', 'A', 'L'),
            (timestamp '2026-07-01', 'A', 'B', 'L'), (timestamp '2026-07-01', 'B', 'A', 'W')
        ) t(start_at, archetype, opponent_archetype, result)
    """)
    from mtg_metalytics.config import DEFAULT_VARS

    assert DEFAULT_VARS["matchup_window_days"] > DEFAULT_VARS["field_window_days"]
    runner.run(con, {**FIXTURE_VARS, "matchup_window_days": 180}, select=["matchup_matrix"])
    r = rows(con, "from marts.matchup_matrix where archetype = 'A'")[0]
    assert (r["wins"], r["losses"]) == (1, 1)
