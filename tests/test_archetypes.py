import csv

from mtg_metalytics.config import SEEDS_DIR
from tests.conftest import dbt_run, rows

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
    "Gruul Ponza",
    "Hammer Time",
    "Golgari Yawgmoth",
}


def test_seed_covers_required_archetypes_with_consistent_priority():
    with open(SEEDS_DIR / "archetype_rules.csv") as f:
        rules = list(csv.DictReader(f))
    # the owner's original list must stay covered; data-driven additions are allowed
    assert {r["archetype"] for r in rules} >= REQUIRED_ARCHETYPES
    assert all(r["variant"] for r in rules)
    prio: dict[str, set[str]] = {}
    for r in rules:
        prio.setdefault(r["archetype"], set()).add(r["priority"])
        assert int(r["min_copies"]) >= 1
    assert all(len(p) == 1 for p in prio.values()), "one priority per archetype"
    # D25: one name_status per archetype, confirmed or likely
    status: dict[str, set[str]] = {}
    for r in rules:
        status.setdefault(r["archetype"], set()).add(r["name_status"])
    assert all(len(v) == 1 for v in status.values()), "one name_status per archetype"
    assert set().union(*status.values()) <= {"confirmed", "likely"}
    # the owner's original list and the owner-confirmed names stay confirmed
    for a in REQUIRED_ARCHETYPES | {"Dimir Frog"}:
        assert status[a] == {"confirmed"}, a


def test_classification(built):
    got = {
        r["player_name"]: r["archetype"]
        for r in rows(built, "from intermediate.int_deck_archetypes")
    }
    assert got == {
        # DFC name matches; sideboard Blood Moon/Magus must NOT turn this into Gruul Ponza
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
        select * from (values ('Hammer Time', 'a', 'Colossus Hammer', 2, 50, ''),
                              ('Hammer Time', 'a', 'Sigarda''s Aid', 2, 50, ''))
            t(archetype, variant, card_name, min_copies, priority, notes)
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
    from tests.conftest import FIXTURE_VARS

    dbt_run(con, FIXTURE_VARS, select=["banlist", "int_deck_archetypes"])
    got = dict(
        con.execute("select player_key, archetype from intermediate.int_deck_archetypes").fetchall()
    )
    assert got == {"p1": "Unknown", "p2": "Hammer Time"}


def _classify(con, rules, decks):
    """rules: (archetype, variant, card, min_copies, priority); decks: {player: {card: copies}}"""
    from tests.conftest import FIXTURE_VARS

    def q(x):
        return x.replace("'", "''")

    con.execute("create schema if not exists seeds")
    vals = ", ".join(f"('{q(a)}', '{v}', '{q(c)}', {n}, {p}, '')" for a, v, c, n, p in rules)
    con.execute(
        f"create or replace table seeds.archetype_rules as select * from (values {vals})"
        " t(archetype, variant, card_name, min_copies, priority, notes)"
    )
    cards = ", ".join(
        f"('t', '{pl}', 'main', '{q(c)}', '{q(c.lower())}', {n})"
        for pl, d in decks.items()
        for c, n in d.items()
    )
    con.execute(
        f"create or replace table intermediate.int_decklists as select * from (values {cards})"
        " x(tournament_id, player_key, board, card_name, card_key, copies)"
    )
    st = ", ".join(f"('t', '{pl}', '{pl}', 1, true)" for pl in decks)
    con.execute(
        f"create or replace table intermediate.int_standings as select * from (values {st})"
        " x(tournament_id, player_key, player_name, standing, has_decklist)"
    )
    con.execute(
        "create or replace table intermediate.int_tournaments as select 't' as tournament_id,"
        " 'x' as source, 'x' as site, 'paper' as platform, 'paper' as event_type,"
        " timestamp '2026-11-01' as start_at, date '2026-10-26' as start_week"
    )
    dbt_run(con, FIXTURE_VARS, select=["banlist", "int_deck_archetypes"])
    return {
        r[0]: (r[1], r[2])
        for r in con.execute(
            "select player_key, archetype, archetype_variant from intermediate.int_deck_archetypes"
        ).fetchall()
    }


PROWESS = [
    ("Izzet Prowess", "a", "Slickshot Show-Off", 3, 150),
    ("Izzet Prowess", "a", "Monastery Swiftspear", 3, 150),
    ("Izzet Prowess", "b", "Cori-Steel Cutter", 3, 150),
    ("Izzet Prowess", "b", "Dragon's Rage Channeler", 3, 150),
]


def test_any_variant_matches(con):
    got = _classify(
        con,
        PROWESS,
        {
            "va": {"Slickshot Show-Off": 4, "Monastery Swiftspear": 4},
            "vb": {"Cori-Steel Cutter": 4, "Dragon's Rage Channeler": 4},
            "both": {
                "Slickshot Show-Off": 4,
                "Monastery Swiftspear": 4,
                "Cori-Steel Cutter": 4,
                "Dragon's Rage Channeler": 4,
            },
        },
    )
    assert got["va"] == ("Izzet Prowess", "a")
    assert got["vb"] == ("Izzet Prowess", "b")
    assert got["both"] == ("Izzet Prowess", "a")  # ties broken by variant name


def test_requirements_dont_mix_across_variants(con):
    # one card from variant a + one from variant b satisfies neither variant
    got = _classify(con, PROWESS, {"mixed": {"Slickshot Show-Off": 4, "Cori-Steel Cutter": 4}})
    assert got["mixed"] == ("Unknown", None)


def test_priority_beats_variant_order(con):
    rules = [
        *PROWESS,
        ("Bloodchief", "a", "Basking Broodscale", 3, 75),
        ("Eldrazi Ramp", "a", "Sowing Mycospawn", 3, 95),
    ]
    got = _classify(
        con,
        rules,
        {"p": {"Basking Broodscale": 4, "Sowing Mycospawn": 4}, "r": {"Sowing Mycospawn": 4}},
    )
    assert got["p"][0] == "Bloodchief" and got["r"][0] == "Eldrazi Ramp"


def test_real_banlist_status(con):
    from tests.conftest import FIXTURE_VARS

    dbt_run(con, FIXTURE_VARS, select=["archetype_rules", "banlist", "int_archetype_status"])
    st = {
        r[0]: (r[1], r[2])
        for r in con.execute(
            "select archetype, is_dead, banned_cards from intermediate.int_archetype_status"
        ).fetchall()
    }
    # 2026-11-30 ban: Broodscale is a required card of Bloodchief's only variant
    assert st["Eldrazi Bloodchief Combo"] == (True, "Basking Broodscale")
    # Rumble was played by these, but no rule requires it -> they survive
    for a in ["Amulet Titan", "Golgari Yawgmoth", "Eldrazi Ramp", "Gruul Ponza"]:
        assert st[a][0] is False, a
    assert sum(dead for dead, _ in st.values()) == 1


def test_archetype_survives_if_any_variant_is_legal(con):
    from tests.conftest import FIXTURE_VARS

    con.execute("create schema if not exists seeds")
    con.execute("""
        create table seeds.archetype_rules as select * from (values
            ('Combo', 'a', 'Basking Broodscale', 3, 10, 'confirmed', ''),
            ('Combo', 'b', 'Sowing Mycospawn', 3, 10, 'likely', ''),
            ('OnlyBanned', 'a', 'Malevolent Rumble', 2, 20, 'confirmed', ''),
            ('OnlyBanned', 'a', 'Forest', 4, 20, 'confirmed', ''))
        t(archetype, variant, card_name, min_copies, priority, name_status, notes)
    """)
    dbt_run(con, FIXTURE_VARS, select=["banlist", "int_archetype_status"])
    got = {
        r[0]: (r[1], r[2])
        for r in con.execute(
            "select archetype, is_dead, name_status from intermediate.int_archetype_status"
        ).fetchall()
    }
    # any 'likely' row makes the archetype likely (D25)
    assert got == {"Combo": (False, "likely"), "OnlyBanned": (True, "confirmed")}


def test_decks_flag_banned_cards(con):
    got = _classify(
        con,
        PROWESS,
        {
            "rumble": {"Slickshot Show-Off": 4, "Monastery Swiftspear": 4, "Malevolent Rumble": 2},
            "clean": {"Slickshot Show-Off": 4, "Monastery Swiftspear": 4},
        },
    )
    assert got["rumble"] == got["clean"] == ("Izzet Prowess", "a")
    flags = dict(
        con.execute(
            "select player_key, has_banned_card from intermediate.int_deck_archetypes"
        ).fetchall()
    )
    assert flags == {"rumble": True, "clean": False}


def _seed_rules():
    with open(SEEDS_DIR / "archetype_rules.csv") as f:
        return [
            (r["archetype"], r["variant"], r["card_name"], int(r["min_copies"]), int(r["priority"]))
            for r in csv.DictReader(f)
        ]


def test_real_seed_2026_12_03_additions(con):
    """Signature lists for the archetypes added on 2026-12-03, and the precedence they rely on."""
    tron = {"Urza's Tower": 4, "Urza's Mine": 4, "Urza's Power Plant": 4, "Expedition Map": 4}
    temple = {"Eldrazi Temple": 4, "Kozilek's Command": 4}
    omnath = {"Omnath, Locus of Creation": 3, "Leyline Binding": 4}
    oculus = {"Birthing Ritual": 4, "Abhorrent Oculus": 4}
    got = _classify(
        con,
        _seed_rules(),
        {
            "burn": {"Goblin Guide": 4, "Lava Spike": 4, "Monastery Swiftspear": 4},
            "necro": {"Necrodominance": 4, "Soul Spike": 4, "Orcish Bowmasters": 4},
            "oculus": {**oculus, "Endurance": 3, "Subtlety": 2},
            # Omnath lists also run Birthing Ritual (and sometimes Oculus): Omnath wins
            "omnath": {**omnath, **oculus, "Solitude": 4},
            "tron": {**tron, **temple},
            # Mycospawn or Thought-Knot builds with Tron lands are Tron (owner 2026-12-03),
            # unless they run 3+ Thought-Knot Seer (Eldrazi Tron)
            "ramp_with_tron": {**tron, **temple, "Sowing Mycospawn": 4},
            "eldrazi_with_tron": {**tron, "Eldrazi Temple": 4, "Thought-Knot Seer": 2},
            "eldrazi_tron": {**tron, "Eldrazi Temple": 4, "Thought-Knot Seer": 4},
            "breach": {**temple, "Through the Breach": 3},
            "emry": {"Mox Opal": 4, "Emry, Lurker of the Loch": 4},
            "kappa": {"Mox Opal": 4, "Kappa Cannoneer": 3, "Emry, Lurker of the Loch": 4},
            # Murktide is the defining card even with a Prowess package
            "murktide": {
                "Murktide Regent": 3,
                "Cori-Steel Cutter": 4,
                "Dragon's Rage Channeler": 4,
            },
        },
    )
    assert got == {
        "burn": ("Boros Burn", "a"),
        "necro": ("Necrodominance", "a"),
        "oculus": ("Oculus Ritual", "a"),
        "omnath": ("4c Omnath", "a"),
        "tron": ("Colorless Tron", "a"),
        "ramp_with_tron": ("Colorless Tron", "a"),
        "eldrazi_with_tron": ("Colorless Tron", "a"),
        "eldrazi_tron": ("Eldrazi Tron", "a"),
        "breach": ("Izzet Breach", "a"),
        "emry": ("Izzet Affinity", "d"),
        "kappa": ("Izzet Affinity", "b"),
        "murktide": ("Izzet Murktide", "a"),
    }


def test_real_seed_belcher_and_ponza(con):
    rituals = {"Pyretic Ritual": 4, "Desperate Ritual": 4, "Irencrag Feat": 4}
    got = _classify(
        con,
        _seed_rules(),
        {
            "blue": {"Goblin Charbelcher": 4, "Lotus Bloom": 4, "Tameshi, Reality Architect": 4},
            "red": {"Goblin Charbelcher": 4, **rituals, "Pinnacle Monk": 4},
            # Medallion alone doesn't make a Belcher deck Ruby Storm
            "red_medallion": {"Goblin Charbelcher": 4, **rituals, "Ruby Medallion": 4},
            "storm": {"Ruby Medallion": 4, **rituals, "Past in Flames": 3},
            "ponza_magus": {"Blood Moon": 4, "Magus of the Moon": 2},
            "ponza_sprawl": {"Utopia Sprawl": 4, "Blood Moon": 3, "Stomping Ground": 3},
            "ponza_pillage": {"Pillage": 3, "Blood Moon": 2},
            # Sprawl ramp into Eldrazi keeps its label even with a couple of Moons
            "ramp": {
                "Utopia Sprawl": 4,
                "Blood Moon": 2,
                "Sowing Mycospawn": 4,
                "Kozilek's Command": 3,
            },
        },
    )
    assert {k: v[0] for k, v in got.items()} == {
        "blue": "Blue Belcher",
        "red": "Red Belcher",
        "red_medallion": "Red Belcher",
        "storm": "Ruby Storm",
        "ponza_magus": "Gruul Ponza",
        "ponza_sprawl": "Gruul Ponza",
        "ponza_pillage": "Gruul Ponza",
        "ramp": "Eldrazi Ramp",
    }


def test_real_seed_mtgoformatdata_reconciliation(con):
    """D30: rules ported from MTGOFormatData, and the Goryo / Energy split out of Esper Blink."""
    blink = {"Ephemerate": 4, "Solitude": 3}
    got = _classify(
        con,
        _seed_rules(),
        {
            "blink": {**blink, "Phelia, Exuberant Shepherd": 3},
            # Goryo lists play the Blink package too: Goryo's Vengeance wins
            "goryo": {**blink, "Goryo's Vengeance": 4, "Griselbrand": 1},
            "goryo_atraxa": {**blink, "Goryo's Vengeance": 3, "Atraxa, Grand Unifier": 2},
            # Jeskai Energy with Ephemerate + Solitude is an Energy deck
            "energy": {**blink, "Guide of Souls": 4, "Ajani, Nacatl Pariah": 4},
            "neobrand": {"Allosaurus Rider": 4, "Neoform": 4, "Griselbrand": 1},
            "samwise": {"Samwise Gamgee": 2, "Thrumming Hivepool": 2},
            "fling": {"Cosmogoyf": 4, "Serum Powder": 4, "Fling": 4},
            "hollow": {"Hollow One": 4, "Burning Inquiry": 4, "Goblin Lore": 4},
            "mill": {"Ruin Crab": 4, "Mesmeric Orb": 4},
            "merfolk": {"Silvergill Adept": 4, "Master of the Pearl Trident": 4},
            "phoenix": {"Arclight Phoenix": 4, "Thought Scour": 4},
            "creativity": {"Indomitable Creativity": 4, "Dwarven Mine": 2},
            # Hollow One inside a Moonshadow list keeps the older label
            "moonshadow_hollow": {"Moonshadow": 4, "Hollow One": 2, "Burning Inquiry": 2},
        },
    )
    assert {k: v[0] for k, v in got.items()} == {
        "blink": "Esper Blink",
        "goryo": "Goryo's Vengeance",
        "goryo_atraxa": "Goryo's Vengeance",
        "energy": "Boros Energy",
        "neobrand": "Neobrand",
        "samwise": "Samwise",
        "fling": "Cosmogoyf Fling",
        "hollow": "Hollow One",
        "mill": "Mill",
        "merfolk": "Merfolk",
        "phoenix": "Izzet Phoenix",
        "creativity": "Creativity",
        "moonshadow_hollow": "Rakdos Moonshadow",
    }


def test_real_seed_2026_12_17_unknown_clusters(con):
    """Three archetypes found as clusters of Unknown decks (metalytics_analyses 06). They come
    after every older rule, so decks an older rule claims keep their label."""
    got = _classify(
        con,
        _seed_rules(),
        {
            "graveyard_phoenix": {"Stitcher's Supplier": 4, "Darklight Phoenix": 3},
            "graveyard_tower": {"Stitcher's Supplier": 4, "Phyrexian Tower": 3},
            "valakut_w6": {"Valakut, the Molten Pinnacle": 2, "Wrenn and Six": 4},
            "valakut_dryad": {"Valakut, the Molten Pinnacle": 4, "Dryad of the Ilysian Grove": 4},
            "dimir_ruin": {"Counterspell": 4, "Watery Grave": 2, "Field of Ruin": 2},
            "dimir_snap": {"Counterspell": 4, "Watery Grave": 2, "Snapcaster Mage": 2},
            # Azorius Control (no Watery Grave) is not Dimir Control
            "azorius": {"Counterspell": 4, "Field of Ruin": 2, "Snapcaster Mage": 2},
            # Moonshadow lists with the graveyard package keep the older label
            "moonshadow": {"Moonshadow": 4, "Stitcher's Supplier": 4, "Darklight Phoenix": 2},
            # Frog lists with Counterspell + Watery Grave stay Dimir Frog
            "frog": {
                "Psychic Frog": 4,
                "Orcish Bowmasters": 3,
                "Counterspell": 4,
                "Watery Grave": 2,
                "Field of Ruin": 1,
            },
        },
    )
    got = {k: v[0] for k, v in got.items()}
    assert got == {
        "graveyard_phoenix": "Golgari Graveyard",
        "graveyard_tower": "Golgari Graveyard",
        "valakut_w6": "Gruul Valakut",
        "valakut_dryad": "Gruul Valakut",
        "dimir_ruin": "Dimir Control",
        "dimir_snap": "Dimir Control",
        "azorius": got["azorius"],
        "moonshadow": "Rakdos Moonshadow",
        "frog": "Dimir Frog",
    }
    assert got["azorius"] != "Dimir Control"
