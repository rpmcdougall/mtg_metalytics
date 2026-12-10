"""Card colours from Scryfall (D27): the seed writer, int_card_colors and archetype_colors."""

import csv
import gzip
import json
import re
from pathlib import Path

import httpx
import pytest

from mtg_metalytics import scryfall
from tests import reference as ref
from tests.conftest import FIXTURE_VARS, dbt_run, rows

LAST = "2026-11-30"


def _card(name, colors=None, mana_cost=None, type_line="Instant", modern="legal", faces=None):
    card = {"name": name, "legalities": {"modern": modern}, "type_line": type_line}
    if colors is not None:
        card["colors"] = colors
    if mana_cost is not None:
        card["mana_cost"] = mana_cost
    if faces:
        card["card_faces"] = faces
    return card


# --- the seed writer (Python, I/O only) ----------------------------------------------------------

SCRYFALL_CARDS = [
    _card("Dismember", ["B"], "{1}{B/P}{B/P}"),
    _card("Wear // Tear", ["R", "W"], "{1}{R} // {W}", "Instant // Instant"),
    # MDFC: colours and cost live on the faces, the card-level type line names both
    _card(
        "Sink into Stupor // Soporific Springs",
        type_line="Instant // Land",
        faces=[
            {"colors": ["U"], "mana_cost": "{1}{U}{U}", "type_line": "Instant"},
            {"colors": [], "mana_cost": "", "type_line": "Land"},
        ],
    ),
    _card('Dr. Leonard "Bones" McCoy', ["G"], "{1}{G}{G}", "Legendary Creature"),
    _card("Black Lotus", [], "{0}", "Artifact", modern="not_legal"),
    _card("Mox Opal", [], "{0}", "Legendary Artifact", modern="banned"),
    _card("Dismember", ["B"], "{1}{B/P}{B/P}"),  # a second printing: first wins
]


def test_to_row_and_iter_rows():
    lines = [json.dumps(c) for c in SCRYFALL_CARDS] + [""]
    got = {r["card_key"]: r for r in scryfall.iter_rows(lines)}
    assert set(got) == {
        "dismember",
        "wear",
        "sink into stupor",
        "dr. leonard bones mccoy",
        "mox opal",
    }
    assert got["wear"]["colors"] == "WR"  # WUBRG order, not Scryfall's
    stupor = got["sink into stupor"]
    assert (stupor["colors"], stupor["mana_cost"], stupor["type_line"]) == (
        "U",
        "{1}{U}{U}",
        "Instant // Land",
    )
    assert got["mox opal"]["colors"] == ""  # banned cards stay: they're in the history


def test_download_and_write_seed(tmp_path):
    body = gzip.compress("\n".join(json.dumps(c) for c in SCRYFALL_CARDS).encode())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.scryfall.com":
            assert request.headers["user-agent"].startswith("mtg-metalytics")
            return httpx.Response(200, json={"jsonl_download_uri": "https://data.scryfall.io/o.gz"})
        return httpx.Response(200, content=body)

    lines = scryfall.download_lines(transport=httpx.MockTransport(handler))
    path = tmp_path / "card_colors.csv"
    assert scryfall.write_seed(scryfall.iter_rows(lines), path) == 5
    text = path.read_text().splitlines()
    assert text[0] == ",".join(scryfall.SEED_COLUMNS)
    keys = [ln.split(",")[0] for ln in text[1:]]
    assert keys == sorted(keys)
    assert '"' not in path.read_text().replace('"Wear // Tear"', "")  # no embedded quotes


# --- int_card_colors (SQL) -----------------------------------------------------------------------

CARDS = [
    # card_key, colors, mana_cost, type_line
    ("dismember", "B", "{1}{B/P}{B/P}", "Instant"),
    ("kitchen finks", "WG", "{1}{G/W}{G/W}", "Creature — Ouphe"),
    ("manamorphose", "RG", "{1}{R/G}", "Instant"),
    ("wear", "WR", "{1}{R} // {W}", "Instant // Instant"),
    ("living end", "B", "", "Sorcery"),
    ("boseiju, who endures", "", "", "Legendary Land"),
    ("sink into stupor", "U", "{1}{U}{U}", "Instant // Land"),
    ("spectral procession", "W", "{2/W}{2/W}{2/W}", "Sorcery"),
    ("thoughtseize", "B", "{B}", "Sorcery"),
    ("bolt", "R", "{R}", "Instant"),
    ("cryptic", "U", "{1}{U}{U}{U}", "Instant"),
]


def _seed(con, cards=CARDS):
    con.execute("create schema if not exists seeds")
    con.execute(
        "create or replace table seeds.card_colors as select * from (values "
        + ", ".join(
            f"('{k.replace(chr(39), chr(39) * 2)}', '{k}', '{c}', '{m}', '{t}')"
            for k, c, m, t in cards
        )
        + ") t(card_key, card_name, colors, mana_cost, type_line)"
    )


def test_card_colors_match_reference(con):
    _seed(con)
    dbt_run(con, FIXTURE_VARS, select=["int_card_colors"])
    got = {r["card_key"]: r for r in rows(con, "from intermediate.int_card_colors")}
    for key, colors, cost, _type_line in CARDS:
        want = ref.card_cast_colors(cost, colors)
        assert (got[key]["cast_colors"], got[key]["hybrid_colors"]) == want, key
    assert got["dismember"]["cast_colors"] == ""  # Phyrexian: any deck
    assert (got["kitchen finks"]["cast_colors"], got["kitchen finks"]["hybrid_colors"]) == (
        "",
        "WG",
    )
    assert got["wear"]["cast_colors"] == "WR"
    assert got["living end"]["cast_colors"] == "B"  # no cost: falls back to colours
    assert got["spectral procession"]["cast_colors"] == ""  # two-brid
    assert got["boseiju, who endures"]["is_land"]
    stupor = got["sink into stupor"]
    assert not stupor["is_land"] and stupor["has_land_face"]


@pytest.mark.parametrize(
    ("cast", "hybrid", "chosen", "fits"),
    [("", "WG", "G", True), ("", "WG", "U", False), ("WR", "", "WR", True), ("WR", "", "R", False)],
)
def test_card_fits_reference(cast, hybrid, chosen, fits):
    assert ref.card_fits(cast, hybrid, chosen) is fits


# --- archetype_colors (SQL) ----------------------------------------------------------------------


def test_archetype_colors_match_reference(con):
    _seed(con)
    con.execute("create schema if not exists intermediate")
    con.execute(
        "create or replace table intermediate.int_tournaments as select * from (values "
        f"('e1', timestamp '{LAST}'), ('e0', timestamp '2026-05-01')) t(tournament_id, start_at)"
    )
    decks = [
        ("e1", "p1", "Jeskai"),
        ("e1", "p2", "Jeskai"),
        ("e1", "p3", "Jeskai"),
        ("e1", "p4", "Jeskai"),
        ("e1", "u1", "Unknown"),
        ("e0", "old", "Jeskai"),  # outside the 90-day window
    ]
    con.execute(
        "create or replace table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(
            f"('{t}', '{p}', '{a}', timestamp '{LAST if t == 'e1' else '2026-05-01'}')"
            for t, p, a in decks
        )
        + ") t(tournament_id, player_key, archetype, start_at)"
    )
    main = {
        "p1": ["bolt", "cryptic", "wear"],  # W via Wear // Tear
        "p2": ["bolt", "cryptic", "manamorphose"],  # hybrid adds nothing
        "p3": ["bolt", "dismember", "sink into stupor"],  # land-backed MDFC adds nothing
        "p4": ["bolt", "cryptic", "boseiju, who endures", "not in seed"],
        "u1": ["thoughtseize"],
        "old": ["thoughtseize"],
    }
    lists = [(t, p, c) for t, p, _ in decks for c in main[p]]
    lists.append(("e1", "p1", "thoughtseize"))  # sideboard: ignored below
    con.execute(
        "create or replace table intermediate.int_decklists as select * from (values "
        + ", ".join(
            f"('{t}', '{p}', '{'side' if (p, c) == ('p1', 'thoughtseize') else 'main'}', "
            f"'{c.replace(chr(39), chr(39) * 2)}', 4)"
            for t, p, c in lists
        )
        + ") t(tournament_id, player_key, board, card_key, copies)"
    )
    dbt_run(
        con,
        {**FIXTURE_VARS, "sideboard_window_days": 90},
        select=["int_card_colors", "archetype_colors"],
    )
    got = rows(con, "from marts.archetype_colors")
    assert [r["archetype"] for r in got] == ["Jeskai"]  # no Unknown, window applied
    needs = {"p1": "WUR", "p2": "UR", "p3": "R", "p4": "UR"}
    colors, shares = ref.archetype_colors(list(needs.values()))
    row = got[0]
    assert (row["decks"], row["colors"]) == (4, colors) == (4, "UR")
    for c in "WUBRG":
        assert row[f"share_{c.lower()}"] == pytest.approx(shares[c])


# --- card_key normalisation (macros/card_key.sql) ------------------------------------------------

MACRO = Path(__file__).parents[1] / "macros" / "card_key.sql"
SEED = Path(__file__).parents[1] / "seeds" / "card_colors.csv"


def test_single_slash_card_names_are_listed_in_the_macro():
    """A Scryfall refresh that adds a name with a '/' outside ' // ' must extend SLASH_NAMES, or
    staging would cut it at the slash as if it were a split card."""
    listed = set(
        re.findall(r"'([^']+)'", re.search(r"SLASH_NAMES = \[(.*?)\]", MACRO.read_text())[1])
    )
    with SEED.open(encoding="utf-8") as fh:
        slashed = {
            r["card_key"] for r in csv.DictReader(fh) if "/" in r["card_name"].replace(" // ", "")
        }
    assert slashed == listed


def test_card_key_treats_single_slash_as_split(con):
    """'Wear/Tear' and 'Wear // Tear' share a key; listed slash names keep theirs. Checked through
    int_archetype_status: a rule card counts as banned only if its key equals the banlist's."""
    con.execute("create schema if not exists seeds")
    con.execute(
        "create or replace table seeds.archetype_rules as select * from (values"
        " ('Split A', 'a', 'Wear/Tear', 1, 10, 'confirmed', ''),"
        " ('Split B', 'a', 'Fire // Ice', 1, 10, 'confirmed', ''),"
        " ('Choco', 'a', 'Summon: Choco/Mog', 1, 10, 'confirmed', ''),"
        " ('Other', 'a', 'Lightning Bolt', 1, 10, 'confirmed', '')"
        ") t(archetype, variant, card_name, min_copies, priority, name_status, notes)"
    )
    con.execute(
        "create or replace table seeds.banlist as select * from (values"
        " ('Wear // Tear', date '2026-01-01', ''), ('Fire/Ice', date '2026-01-01', ''),"
        " ('Summon: Choco', date '2026-01-01', '')"
        ") t(card_name, banned_on, notes)"
    )
    dbt_run(con, FIXTURE_VARS, select=["int_archetype_status"])
    dead = {
        r["archetype"]: r["is_dead"] for r in rows(con, "from intermediate.int_archetype_status")
    }
    assert dead == {"Split A": True, "Split B": True, "Choco": False, "Other": False}
