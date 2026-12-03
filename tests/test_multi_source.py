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


ALL = {**FIXTURE_VARS, "field_platform": "all"}


def test_leagues_excluded_from_meta_share_by_default(built_all):
    # league is dated 2026-11-16 (a Monday, so its own week); it has the only decks that week
    runner.run(built_all, ALL, select=["meta_share"])
    assert _week_decks(built_all, "2026-11-16") == {}
    runner.run(built_all, {**ALL, "include_leagues": 1}, select=["meta_share"])
    assert _week_decks(built_all, "2026-11-16") == {"Boros Energy": 1, "Eldrazi Tron": 1}


@pytest.mark.parametrize("include", [0, 1])
def test_leagues_toggle_in_sleeper_field(built_all, include):
    runner.run(
        built_all,
        {**ALL, "include_leagues": include},
        select=["int_deck_weights", "meta_share_monthly", "sleeper_score"],
    )
    total = built_all.execute("select sum(decks) from marts.sleeper_score").fetchone()[0]
    public = built_all.execute(
        "select count(*) from intermediate.int_deck_archetypes"
        " where event_type <> 'league' or ?::int = 1",
        [include],
    ).fetchone()[0]
    assert total == public


def _field_decks(con, platform):
    return con.execute(
        "select count(*) from intermediate.int_deck_archetypes"
        " where event_type <> 'league' and (? = 'all' or platform = ?)",
        [platform, platform],
    ).fetchone()[0]


@pytest.mark.parametrize("platform", ["paper", "mtgo", "all"])
def test_field_platform_controls_sleeper_field(built_all, platform):
    runner.run(built_all, {**FIXTURE_VARS, "field_platform": platform}, select=["sleeper_score"])
    total, fp = built_all.execute(
        "select sum(decks), any_value(field_platform) from marts.sleeper_score"
    ).fetchone()
    assert total == _field_decks(built_all, platform)
    assert fp == platform


def test_field_platform_defaults_to_paper(built_all):
    # built_all used the defaults: the MTGO challenge week holds no paper decks
    assert built_all.execute(
        "select distinct field_platform from marts.sleeper_score"
    ).fetchall() == [("paper",)]
    assert _week_decks(built_all, "2026-11-09") == _week_decks_paper_only(built_all)


def _week_decks_paper_only(con):
    return dict(
        con.execute(
            "select archetype, count(*) from intermediate.int_deck_archetypes"
            " where platform = 'paper' and start_week = '2026-11-09' group by 1"
        ).fetchall()
    )


def test_matchups_stay_pooled_regardless_of_field(built_all):
    before = built_all.execute("select sum(matches) from marts.matchup_matrix").fetchone()[0]
    runner.run(built_all, {**FIXTURE_VARS, "field_platform": "mtgo"}, select=["matchup_matrix"])
    after = built_all.execute("select sum(matches) from marts.matchup_matrix").fetchone()[0]
    assert before == after


def test_meta_share_by_platform(built_all):
    got = {}
    for platform, archetype, decks, share in built_all.execute(
        "select platform, archetype, decks, share from marts.meta_share_by_platform"
    ).fetchall():
        got.setdefault(platform, {})[archetype] = (decks, share)
    assert set(got) == {"paper", "mtgo", "all"}
    for platform, by_arch in got.items():
        assert sum(s for _, s in by_arch.values()) == pytest.approx(1.0), platform
        assert sum(d for d, _ in by_arch.values()) == _field_decks(built_all, platform)
    # 'all' is exactly paper + mtgo
    for arch, (d, _) in got["all"].items():
        assert d == got["paper"].get(arch, (0, 0))[0] + got["mtgo"].get(arch, (0, 0))[0]
