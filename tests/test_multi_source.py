import pytest

from mtg_metalytics import runner
from tests.conftest import FIXTURE_VARS, rows


def test_tournaments_from_both_sources(built_all):
    got = dict(
        built_all.execute(
            "select site, count(*) from intermediate.int_tournaments group by 1"
        ).fetchall()
    )
    assert got == {"topdeck.gg": 2, "melee.gg": 1, "mtgo.com": 2, "GetPaird": 1}
    sources = built_all.execute(
        "select distinct source from intermediate.int_tournaments order by 1"
    ).fetchall()
    assert [s[0] for s in sources] == ["decklistcache", "topdeck"]


def test_cache_decks_are_classified(built_all):
    got = {
        r["player_key"]: r["archetype"]
        for r in rows(
            built_all,
            "from intermediate.int_deck_archetypes where source <> 'topdeck'",
        )
    }
    assert got["Ana"] == "Boros Energy"  # DFC card name normalised like TopDeck's
    assert got["Ben"] == "Izzet Prowess"
    assert got["Dee"] == "Eldrazi Tron"
    assert got["hal_mtgo"] == "Unknown"
    assert got["kay_mtgo"] == "Boros Energy"  # league deck still classified
    # challenge players without a published deck are not classified at all
    assert "ivy_mtgo" not in got


def test_matchups_pool_sources(built_all):
    mm = {
        (r["archetype"], r["opponent_archetype"]): r
        for r in rows(built_all, "from marts.matchup_matrix")
    }
    be_ip = mm[("Boros Energy", "Izzet Prowess")]
    # TopDeck 2W-1L, Melee R1 + R3 + Finals = 3W, MTGO Challenge final = 1W
    assert (be_ip["wins"], be_ip["losses"], be_ip["matches"]) == (6, 1, 7)
    # paper draw between Amulet and Tron: TopDeck R1 draw + Melee R1 draw
    assert mm[("Amulet Titan", "Eldrazi Tron")]["draws"] == 2
    w = sum(r["wins"] for r in mm.values())
    l_ = sum(r["losses"] for r in mm.values())
    assert w == l_


def _week_decks(con, week):
    return dict(
        con.execute(
            "select archetype, decks from marts.meta_share where start_week = ?", [week]
        ).fetchall()
    )


def test_leagues_excluded_from_meta_share_by_default(built_all):
    # league is dated 2026-11-16 (a Monday, so its own week); it has the only decks that week
    assert _week_decks(built_all, "2026-11-16") == {}
    runner.run(built_all, {**FIXTURE_VARS, "include_leagues": 1}, select=["meta_share"])
    assert _week_decks(built_all, "2026-11-16") == {"Boros Energy": 1, "Eldrazi Tron": 1}


@pytest.mark.parametrize("include", [0, 1])
def test_leagues_toggle_in_sleeper_field(built_all, include):
    runner.run(built_all, {**FIXTURE_VARS, "include_leagues": include}, select=["sleeper_score"])
    total = built_all.execute("select sum(decks) from marts.sleeper_score").fetchone()[0]
    public = built_all.execute(
        "select count(*) from intermediate.int_deck_archetypes"
        " where event_type <> 'league' or ?::int = 1",
        [include],
    ).fetchone()[0]
    assert total == public
