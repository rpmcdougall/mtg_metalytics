"""Post-ban field (D20): dead archetypes leave the field; affected ones carry a caveat."""

import pytest

from mtg_metalytics import runner
from mtg_metalytics.config import DEFAULT_VARS
from tests.conftest import rows

MODELS = [
    "archetype_rules",
    "banlist",
    "int_archetype_status",
    "int_deck_weights",
    "meta_share_monthly",
    "sleeper_score",
]
# archetype: (decks, decks that ran a now-banned card)
FIELD = {
    "Eldrazi Bloodchief Combo": (30, 30),  # dead: its rule requires Basking Broodscale
    "Amulet Titan": (20, 15),  # affected: 75% played Malevolent Rumble
    "Esper Blink": (50, 0),
}
VARS = {**DEFAULT_VARS, "top_n": 2}


@pytest.fixture
def field(con):
    vals, i = [], 0
    for a, (n, banned) in FIELD.items():
        for k in range(n):
            i += 1
            vals.append(
                f"('t', 'p{i}', '{a}', timestamp '2026-11-29', date '2026-11-23', 'paper', 'paper',"
                f" {'true' if k < banned else 'false'})"
            )
    con.execute(
        "create table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(vals)
        + ") t(tournament_id, player_key, archetype, start_at, start_week, event_type, platform,"
        " has_banned_card)"
    )
    con.execute(
        "create table intermediate.int_tournaments as select timestamp '2026-11-29' as start_at"
    )
    con.execute(
        "create table marts.matchup_matrix (archetype varchar, opponent_archetype varchar,"
        " wins int, losses int, draws int, matches int, win_rate double)"
    )
    return con


def _sleeper(con, **overrides):
    runner.run(con, {**VARS, **overrides}, select=MODELS)
    return {r["archetype"]: r for r in rows(con, "from marts.sleeper_score")}


def test_dead_archetype_leaves_the_field(field):
    got = _sleeper(field)
    assert "Eldrazi Bloodchief Combo" not in got
    # its share is spread over the survivors: 20 / 70 and 50 / 70
    assert got["Amulet Titan"]["share"] == pytest.approx(20 / 70)
    assert got["Esper Blink"]["share"] == pytest.approx(50 / 70)
    assert all(r["post_ban_field"] for r in got.values())


def test_affected_archetype_keeps_a_caveat(field):
    got = _sleeper(field)
    assert got["Amulet Titan"]["banned_card_pct"] == pytest.approx(0.75)
    assert got["Esper Blink"]["banned_card_pct"] == pytest.approx(0.0)


def test_pre_ban_view_on_request(field):
    got = _sleeper(field, post_ban_field=0)
    assert got["Eldrazi Bloodchief Combo"]["share"] == pytest.approx(30 / 100)
    assert not any(r["post_ban_field"] for r in got.values())


def test_report_names_excluded_and_flags_caveat(field):
    from mtg_metalytics.report import sleeper_markdown

    _sleeper(field)
    md = sleeper_markdown(field)
    assert "post-ban, excludes Eldrazi Bloodchief Combo" in md
    assert "⚠ 75% ran a banned card" in md
    assert "Eldrazi Bloodchief Combo |" not in md  # not a row


def test_no_data_rows_sort_last(field):
    from mtg_metalytics.report import SLEEPER_SQL

    _sleeper(field)
    # no matchup data at all here: every row has coverage 0, ordering must still work
    assert len(field.execute(SLEEPER_SQL, [25]).fetchall()) == 2
