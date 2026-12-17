"""D32: `as_of` rebuilds the warehouse as if that day were the latest in the data."""

from tests.conftest import FIXTURE_VARS, dbt_run, rows

INT_MODELS = [
    "banlist",
    "archetype_rules",
    "int_tournaments",
    "int_standings",
    "int_decklists",
    "int_matches",
    "int_archetype_status",
    "int_deck_archetypes",
]


def counts(con):
    return {
        t: con.execute(f"select count(*) from intermediate.{t}").fetchone()[0]
        for t in ("int_tournaments", "int_standings", "int_decklists", "int_matches")
    }


def test_as_of_cuts_every_union_at_the_same_date(built_all):
    con = built_all
    before = counts(con)
    dates = [
        r["d"]
        for r in rows(
            con, "select distinct start_at::date as d from intermediate.int_tournaments order by 1"
        )
    ]
    assert len(dates) >= 2, "fixture needs events on two dates"
    cutoff = dates[-2]

    dbt_run(con, {**FIXTURE_VARS, "as_of": cutoff.isoformat()}, select=INT_MODELS)
    after = counts(con)
    latest = con.execute("select max(start_at)::date from intermediate.int_tournaments").fetchone()[
        0
    ]
    assert latest == cutoff  # the cutoff day itself is kept
    assert all(after[t] < before[t] for t in ("int_tournaments", "int_decklists"))
    for t in ("int_standings", "int_decklists", "int_matches"):
        orphans = con.execute(
            f"select count(*) from intermediate.{t} "
            "where tournament_id not in (select tournament_id from intermediate.int_tournaments)"
        ).fetchone()[0]
        assert orphans == 0, t

    # "" (the default) brings everything back
    dbt_run(con, FIXTURE_VARS, select=INT_MODELS)
    assert counts(con) == before


def test_as_of_ignores_bans_announced_later(built_all):
    con = built_all
    dead = {
        r["archetype"]
        for r in rows(con, "select archetype from intermediate.int_archetype_status where is_dead")
    }
    assert "Eldrazi Bloodchief Combo" in dead  # banned 2026-11-30 (seeds/banlist.csv)

    dbt_run(con, {**FIXTURE_VARS, "as_of": "2026-11-29"}, select=INT_MODELS)
    dead = {
        r["archetype"]
        for r in rows(con, "select archetype from intermediate.int_archetype_status where is_dead")
    }
    flagged = con.execute(
        "select count(*) from intermediate.int_deck_archetypes where has_banned_card"
    ).fetchone()[0]
    assert dead == set() and flagged == 0

    dbt_run(con, {**FIXTURE_VARS, "as_of": "2026-11-30"}, select=INT_MODELS)
    assert con.execute(
        "select is_dead from intermediate.int_archetype_status"
        " where archetype = 'Eldrazi Bloodchief Combo'"
    ).fetchone()[0]
