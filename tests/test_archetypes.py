import csv

from mtg_metalytics.config import SEEDS_DIR
from tests.conftest import rows

REQUIRED_ARCHETYPES = {
    "Eldrazi Bloodchief Combo",
    "Izzet Prowess",
    "Boros Energy",
    "Azorius Control",
    "Rakdos Moonshadow",
    "Izzet Affinity",
    "Domain Aggro",
    "Esper Blink",
    "Amulet Titan",
    "Esper Reanimator",
    "Ruby Storm",
    "Devoted Druid Combo",
    "Eldrazi Tron",
    "Living End",
    "Boros Ponza",
    "Hammer Time",
    "Golgari Yawgmoth",
}


def test_seed_covers_required_archetypes_with_consistent_priority():
    with open(SEEDS_DIR / "archetype_rules.csv") as f:
        rules = list(csv.DictReader(f))
    assert {r["archetype"] for r in rules} == REQUIRED_ARCHETYPES
    prio: dict[str, set[str]] = {}
    for r in rules:
        prio.setdefault(r["archetype"], set()).add(r["priority"])
        assert int(r["min_copies"]) >= 1
    assert all(len(p) == 1 for p in prio.values()), "one priority per archetype"


def test_classification(built):
    got = {
        r["player_name"]: r["archetype"]
        for r in rows(built, "from intermediate.int_deck_archetypes")
    }
    assert got == {
        # DFC name matches; sideboard Blood Moon/Magus must NOT turn this into Boros Ponza
        "Alice": "Boros Energy",
        "Gina": "Boros Energy",
        "Bob": "Izzet Prowess",
        "Hank": "Izzet Prowess",
        "Carol": "Amulet Titan",
        "Ivy": "Amulet Titan",
        # also fully matches the Eldrazi catch-all; lower priority number wins
        "Dave": "Eldrazi Tron",
        # partial matches only -> Unknown
        "Erin": "Unknown",
        # Frank has no public list -> not present at all
    }


def test_partial_rule_match_is_not_enough(con):
    con.execute("create schema if not exists seeds")
    con.execute("""
        create table seeds.archetype_rules as
        select * from (values ('Hammer Time', 'Colossus Hammer', 2, 50, ''),
                              ('Hammer Time', 'Sigarda''s Aid', 2, 50, ''))
            t(archetype, card_name, min_copies, priority, notes)
    """)
    con.execute(
        "create table intermediate.int_decklists as select * from (values "
        "('t', 'p1', 'main', 'Colossus Hammer', 'colossus hammer', 4), "
        "('t', 'p1', 'main', 'Sigarda''s Aid', 'sigarda''s aid', 1), "  # below min
        "('t', 'p2', 'main', 'Colossus Hammer', 'colossus hammer', 2), "
        "('t', 'p2', 'main', 'Sigarda''s Aid', 'sigarda''s aid', 2)) "
        "x(tournament_id, player_key, board, card_name, card_key, copies)"
    )
    con.execute(
        "create table intermediate.int_standings as select * from (values "
        "('t', 'p1', 'P1', 1, true), ('t', 'p2', 'P2', 2, true)) "
        "x(tournament_id, player_key, player_name, standing, has_decklist)"
    )
    con.execute(
        "create table intermediate.int_tournaments as select 't' as tournament_id, "
        "'topdeck' as source, 'topdeck.gg' as site, 'paper' as platform, 'paper' as event_type, "
        "timestamp '2026-11-01' as start_at, date '2026-10-26' as start_week"
    )
    from mtg_metalytics import runner
    from tests.conftest import FIXTURE_VARS

    runner.run(con, FIXTURE_VARS, select=["int_deck_archetypes"])
    got = dict(
        con.execute("select player_key, archetype from intermediate.int_deck_archetypes").fetchall()
    )
    assert got == {"p1": "Unknown", "p2": "Hammer Time"}
