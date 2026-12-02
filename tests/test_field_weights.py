import pytest

from mtg_metalytics import runner
from mtg_metalytics.config import DEFAULT_VARS
from tests.reference import field_weights, weighted_shares

# (week, event, archetype, n decks). Week 1 has one giant event that is almost all "B" (like the
# Oct 5 2026 week); week 3 is a 5-deck week that must not swing the field.
SPEC = [
    ("2026-10-05", "giant", "A", 40),
    ("2026-10-05", "giant", "B", 360),
    ("2026-10-05", "small", "A", 20),
    ("2026-10-12", "normal", "A", 30),
    ("2026-10-12", "normal", "B", 20),
    ("2026-10-19", "tiny", "A", 5),
]
VARS = {**DEFAULT_VARS, "field_event_cap": 128, "field_week_cap": 100}


def _decks():
    return [(w, e, a) for w, e, a, n in SPEC for _ in range(n)]


@pytest.fixture
def weighted(con):
    rows, i = [], 0
    for w, e, a, n in SPEC:
        for _ in range(n):
            i += 1
            rows.append(
                f"('{e}', 'p{i}', '{a}', timestamp '{w}', date '{w}', 'paper', 'paper', false)"
            )
    con.execute(
        "create table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(rows)
        + ") t(tournament_id, player_key, archetype, start_at, start_week, event_type, platform,"
        " has_banned_card)"
    )
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-10-19' as start_at"
    )
    runner.run(con, VARS, select=["int_deck_weights", "meta_share_by_platform"])
    return con


def test_weights_match_reference(weighted):
    expected = field_weights(_decks(), 128, 100)
    got = [
        r[0]
        for r in weighted.execute(
            "select weight from intermediate.int_deck_weights where scope = 'paper'"
            " order by cast(substr(player_key, 2) as int)"
        ).fetchall()
    ]
    assert got == pytest.approx(expected)


def test_caps_hold(weighted):
    per_event = dict(
        weighted.execute(
            "select tournament_id, sum(event_weight) from intermediate.int_deck_weights"
            " where scope = 'paper' group by 1"
        ).fetchall()
    )
    assert per_event["giant"] == pytest.approx(128)  # 400 decks -> counts as 128
    assert per_event["small"] == pytest.approx(20)  # under the cap: unchanged
    per_week = dict(
        weighted.execute(
            "select start_week::varchar, sum(weight) from intermediate.int_deck_weights"
            " where scope = 'paper' group by 1"
        ).fetchall()
    )
    assert per_week["2026-10-05"] == pytest.approx(100)  # capped
    assert per_week["2026-10-12"] == pytest.approx(50)  # under the cap: its real size
    assert per_week["2026-10-19"] == pytest.approx(5)  # thin week counts by its size


def test_shares_match_reference_and_differ_from_raw(weighted):
    got = {
        a: (s, su)
        for a, s, su in weighted.execute(
            "select archetype, share, share_unweighted from marts.meta_share_by_platform"
            " where platform = 'paper'"
        ).fetchall()
    }
    expected = weighted_shares(_decks(), field_weights(_decks(), 128, 100))
    for a, (s, _) in got.items():
        assert s == pytest.approx(expected[a])
    # raw counts: B dominates via the giant event; weighted: A recovers
    assert got["B"][1] > 0.7 and got["A"][0] > got["A"][1]


def test_all_scope_mirrors_platform_when_single_platform(weighted):
    rows = weighted.execute(
        "select platform, archetype, share from marts.meta_share_by_platform order by 1, 2"
    ).fetchall()
    by = {(p, a): s for p, a, s in rows}
    assert by[("all", "A")] == pytest.approx(by[("paper", "A")])
