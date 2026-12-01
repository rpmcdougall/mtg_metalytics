from datetime import date

import pytest

from mtg_metalytics import decklistcache as dc
from mtg_metalytics import runner
from tests.conftest import FIXTURE_VARS, FIXTURES, rows

MODELS = [
    "stg_decklistcache__tournaments",
    "stg_decklistcache__standings",
    "stg_decklistcache__decklists",
    "stg_decklistcache__matches",
]
MELEE = "melee.gg/2026/11/14/modern-weekly-111-2026-11-14"
CHALLENGE = "mtgo.com_limited_data/2026/11/15/modern-challenge-32-2026-11-1512345"
LEAGUE = "mtgo.com_limited_data/2026/11/16/modern-league-2026-11-1611337"


@pytest.fixture
def staged(con):
    files = list(dc.iter_files(FIXTURES / "decklistcache", date(2026, 1, 1), date(2026, 12, 31)))
    dc.land(con, files)
    runner.run(con, FIXTURE_VARS, select=MODELS)
    return con


def test_tournaments(staged):
    t = {r["tournament_id"]: r for r in rows(staged, "from staging.stg_decklistcache__tournaments")}
    assert len(t) == 4  # Legacy file excluded at ingest
    assert (t[MELEE]["platform"], t[MELEE]["event_type"]) == ("paper", "paper")
    assert (t[CHALLENGE]["platform"], t[CHALLENGE]["event_type"]) == ("mtgo", "challenge")
    assert t[LEAGUE]["event_type"] == "league"
    assert str(t[MELEE]["start_at"]) == "2026-11-14 00:00:00"
    assert t[CHALLENGE]["player_count"] == 6


def test_standings_union_of_standings_and_decks(staged):
    s = rows(staged, "from staging.stg_decklistcache__standings")
    by_t = {}
    for r in s:
        by_t.setdefault(r["tournament_id"], []).append(r)
    # challenge: 6 standings, 4 with published decks
    assert len(by_t[CHALLENGE]) == 6
    assert sum(r["has_decklist"] for r in by_t[CHALLENGE]) == 4
    # league: no standings, but both 5-0 decks appear as players with decklists
    league = by_t[LEAGUE]
    assert len(league) == 2 and all(r["has_decklist"] and r["standing"] is None for r in league)
    assert {r["result_label"] for r in league} == {"5-0"}
    assert all(r["player_key"] for r in s)


def test_decklists(staged):
    d = rows(
        staged,
        "from staging.stg_decklistcache__decklists where tournament_id = ?",
        [MELEE],
    )
    by = {(r["player_key"], r["board"], r["card_key"]): r["copies"] for r in d}
    assert by[("Ana", "main", "ajani, nacatl pariah")] == 3
    assert by[("Ana", "side", "blood moon")] == 3
    assert not [r for r in d if r["player_key"] == "Cy" and r["board"] == "side"]


def test_matches(staged):
    m = rows(
        staged,
        "from staging.stg_decklistcache__matches where tournament_id = ?",
        [MELEE],
    )
    # R1 2 + R2 2 + R3 1 (bye dropped) + Finals 1 = 6 matches, two seats each
    assert len(m) == 12
    key = {(r["round_label"], r["player_key"], r["opponent_key"]): r for r in m}
    assert key[("Round 1", "Cy", "Dee")]["result"] == "D"
    assert key[("Round 1", "Ben", "Ana")]["result"] == "L"
    assert key[("Finals", "Ana", "Ben")]["is_top_cut"]
    assert key[("Round 2", "Ana", "Cy")]["round_number"] == 2
    assert not [r for r in m if r["opponent_key"] == "-"]


def test_challenge_has_bracket_only(staged):
    m = rows(staged, "from staging.stg_decklistcache__matches where tournament_id = ?", [CHALLENGE])
    assert len(m) == 6 and all(r["is_top_cut"] for r in m)


def test_results_mirror(staged):
    w, l_ = staged.execute(
        "select count(*) filter (where result = 'W'), count(*) filter (where result = 'L') "
        "from staging.stg_decklistcache__matches"
    ).fetchone()
    assert w == l_
