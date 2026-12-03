from datetime import date

import pytest

from mtg_metalytics import decklistcache as dc
from tests.conftest import FIXTURE_VARS, FIXTURES, dbt_run, rows

MODELS = [
    "stg_decklistcache__tournaments",
    "stg_decklistcache__ambiguous_players",
    "stg_decklistcache__decks",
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
    dbt_run(con, FIXTURE_VARS, select=MODELS)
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


# --- identity and duplicate listings (D24 step C; found by dbt tests on 12 months of data) ----

PAPER_DUP = "melee.gg/2026/11/21/modern-dup-2026-11-21"
LEAGUE_DUP = "mtgo.com_limited_data/2026/11/22/modern-league-2026-11-2299"


def _deck(player, card="Ragavan, Nimble Pilferer", n=4):
    return {
        "Player": player,
        "Result": "5-0",
        "Mainboard": [{"Count": n, "CardName": card}],
        "Sideboard": [],
    }


def _standing(player, rank):
    return {"Player": player, "Rank": rank, "Wins": 1, "Losses": 1, "Draws": 0}


@pytest.fixture
def dup_staged(con):
    paper = {
        "Tournament": {"Date": "2026-11-21", "Name": "Modern Dup", "Formats": "Modern"},
        # two different people both published as "Twin"
        "Standings": [_standing(p, i) for i, p in enumerate(["Ana", "Ben", "Twin", "Twin"], 1)],
        "Decks": [_deck("Ana"), _deck("Ben"), _deck("Twin"), _deck("Twin")],
        "Rounds": [
            {
                "RoundName": "Round 1",
                "Matches": [
                    {"Player1": "Ana", "Player2": "Ben", "Result": "1-1-1"},
                    {"Player1": "Ben", "Player2": "Ana", "Result": "1-1-1"},  # draw, listed twice
                    {"Player1": "Twin", "Player2": "Twin", "Result": "2-0-0"},
                ],
            },
            {
                "RoundName": "Round 2",
                "Matches": [
                    {"Player1": "Ana", "Player2": "Ben", "Result": "0-0-0"},  # unreported half
                    {"Player1": "Ben", "Player2": "Ana", "Result": "0-2-0"},
                    {"Player1": "Ana", "Player2": "Twin", "Result": "2-0-0"},
                ],
            },
        ],
    }
    league = {
        "Tournament": {"Date": "2026-11-22", "Name": "Modern League", "Formats": "Modern"},
        "Standings": [],
        "Rounds": [],
        # the same player went 5-0 twice with different decks
        "Decks": [_deck("kay", "Ragavan, Nimble Pilferer"), _deck("kay", "Thoughtseize", 3)],
    }
    dc.land(
        con,
        [
            dc.CacheFile(PAPER_DUP, "melee.gg", date(2026, 11, 21), paper),
            dc.CacheFile(LEAGUE_DUP, "mtgo.com_limited_data", date(2026, 11, 22), league),
        ],
    )
    dbt_run(con, FIXTURE_VARS, select=MODELS)
    return con


def test_repeat_league_runs_are_separate_decks(dup_staged):
    s = rows(
        dup_staged,
        "from staging.stg_decklistcache__standings where tournament_id = ?",
        [LEAGUE_DUP],
    )
    assert sorted(r["player_key"] for r in s) == ["kay", "kay #2"]
    assert all(r["player_name"] == "kay" and r["has_decklist"] for r in s)
    d = rows(
        dup_staged,
        "from staging.stg_decklistcache__decklists where tournament_id = ?",
        [LEAGUE_DUP],
    )
    assert {(r["player_key"], r["card_key"], r["copies"]) for r in d} == {
        ("kay", "ragavan, nimble pilferer", 4),
        ("kay #2", "thoughtseize", 3),
    }


def test_ambiguous_names_are_dropped_everywhere(dup_staged):
    q = "from staging.{} where tournament_id = ? and {} = 'Twin'"
    for model, col in [
        ("stg_decklistcache__standings", "player_key"),
        ("stg_decklistcache__decklists", "player_key"),
        ("stg_decklistcache__matches", "player_key"),
        ("stg_decklistcache__matches", "opponent_key"),
    ]:
        assert not rows(dup_staged, q.format(model, col), [PAPER_DUP]), model
    amb = rows(dup_staged, "from staging.stg_decklistcache__ambiguous_players")
    assert [(r["tournament_id"], r["player_name"]) for r in amb] == [(PAPER_DUP, "Twin")]


def test_pairings_listed_twice_count_once(dup_staged):
    m = rows(
        dup_staged, "from staging.stg_decklistcache__matches where tournament_id = ?", [PAPER_DUP]
    )
    got = sorted((r["round_label"], r["player_key"], r["result"]) for r in m)
    # R1: one draw (not two); R2: Ana won 2-0 (Ben-Ana '0-2-0'), the '0-0-0' listing dropped;
    # Twin's games gone
    assert got == [
        ("Round 1", "Ana", "D"),
        ("Round 1", "Ben", "D"),
        ("Round 2", "Ana", "W"),
        ("Round 2", "Ben", "L"),
    ]
