"""Sideboard marts (D26): play rates per archetype and with/without matchup lift."""

import pytest

from tests import reference as ref
from tests.conftest import FIXTURE_VARS, dbt_run, rows

VARS = {
    **FIXTURE_VARS,
    "sideboard_window_days": 90,
    "sideboard_recent_days": 28,
    "sideboard_min_decks": 1,
    "matchup_window_days": 180,
    "sideboard_min_matches": 3,
    "confidence_z": 1.96,
}
LAST = "2026-11-30"


def _tables(con, decks, cards, matches=()):
    """decks: (tid, player, archetype, date); cards: (tid, player, board, card, copies);
    matches: (tid, player, archetype, opp_archetype, result, date)."""
    con.execute("create schema if not exists intermediate")
    dates = {d for *_, d in decks} | {m[-1] for m in matches} | {LAST}
    con.execute(
        "create or replace table intermediate.int_tournaments as select * from (values "
        + ", ".join(f"('t{i}', timestamp '{d}')" for i, d in enumerate(sorted(dates)))
        + ") t(tournament_id, start_at)"
    )
    con.execute(
        "create or replace table intermediate.int_deck_archetypes as select * from (values "
        + ", ".join(f"('{t}', '{p}', '{a}', timestamp '{d}')" for t, p, a, d in decks)
        + ") t(tournament_id, player_key, archetype, start_at)"
    )
    con.execute(
        "create or replace table intermediate.int_decklists as select * from (values "
        + ", ".join(f"('{t}', '{p}', '{b}', '{c}', '{c.lower()}', {n})" for t, p, b, c, n in cards)
        + ") t(tournament_id, player_key, board, card_name, card_key, copies)"
    )
    if matches:
        con.execute(
            "create or replace table intermediate.int_archetype_matches as select * from (values "
            + ", ".join(
                f"('{t}', '{p}', '{a}', '{o}', '{r}', timestamp '{d}')"
                for t, p, a, o, r, d in matches
            )
            + ") t(tournament_id, player_key, archetype, opponent_archetype, result, start_at)"
        )


def test_sideboard_play_rates(con):
    decks = [
        ("e1", "a1", "Aggro", "2026-11-25"),  # recent
        ("e1", "a2", "Aggro", "2026-11-20"),  # recent
        ("e2", "a3", "Aggro", "2026-10-01"),  # prior
        ("e2", "a4", "Aggro", "2026-09-15"),  # prior
        ("e3", "a5", "Aggro", "2026-06-01"),  # outside the 90-day window
        ("e1", "u1", "Unknown", "2026-11-25"),
    ]
    cards = [
        ("e1", "a1", "side", "Wear", 2),
        ("e1", "a2", "side", "Wear", 1),
        ("e2", "a3", "side", "Wear", 3),
        ("e1", "a1", "main", "Bolt", 4),  # mainboard: ignored
        ("e2", "a4", "side", "Blood Moon", 2),
        ("e2", "a4", "side", "Blood Moon", 1),  # listed twice: one deck, 3 copies
        ("e3", "a5", "side", "Wear", 4),  # out of window
        ("e1", "u1", "side", "Wear", 2),
    ]
    _tables(con, decks, cards)
    dbt_run(con, VARS, select=["sideboard_cards"])
    got = {(r["archetype"], r["card_name"]): r for r in rows(con, "from marts.sideboard_cards")}
    assert set(got) == {
        ("Aggro", "Wear"),
        ("Aggro", "Blood Moon"),
        ("All decks", "Wear"),
        ("All decks", "Blood Moon"),
    }  # no Unknown rows, no mainboard cards
    wear = got[("Aggro", "Wear")]
    assert (wear["decks"], wear["decks_with_card"]) == (4, 3)
    assert wear["play_rate"] == pytest.approx(3 / 4)
    assert wear["avg_copies"] == pytest.approx(2.0)
    assert wear["play_rate_recent"] == pytest.approx(2 / 2)
    assert wear["play_rate_prior"] == pytest.approx(1 / 2)
    assert wear["play_rate_change"] == pytest.approx(0.5)
    moon = got[("Aggro", "Blood Moon")]
    assert (moon["decks_with_card"], moon["avg_copies"]) == (1, 3)
    everyone = got[("All decks", "Wear")]  # Unknown counts here
    assert (everyone["decks"], everyone["decks_with_card"]) == (5, 4)
    assert everyone["play_rate_recent"] == pytest.approx(3 / 3)


def test_sideboard_min_decks(con):
    decks = [("e1", f"a{i}", "Aggro", "2026-11-25") for i in range(3)]
    cards = [("e1", "a0", "side", "Wear", 2), ("e1", "a1", "side", "Wear", 2)]
    cards += [("e1", "a2", "side", "Pyroblast", 1)]
    _tables(con, decks, cards)
    dbt_run(con, {**VARS, "sideboard_min_decks": 2}, select=["sideboard_cards"])
    names = {r["card_name"] for r in rows(con, "from marts.sideboard_cards")}
    assert names == {"Wear"}


def test_matchup_lift_matches_reference(con):
    score = {"W": 1.0, "D": 0.5, "L": 0.0}
    with_results = ["W", "W", "D", "L", "W", "W"]
    without_results = ["L", "L", "W", "D", "L"]
    decks, cards, matches = [], [], []
    for i, r in enumerate(with_results + without_results):
        p, o = f"a{i}", f"b{i}"
        decks += [("e1", p, "Aggro", LAST), ("e1", o, "Control", LAST)]
        if i < len(with_results):
            cards.append(("e1", p, "side", "Wear", 2))
        opp = {"W": "L", "L": "W", "D": "D"}[r]
        matches += [
            ("e1", p, "Aggro", "Control", r, LAST),
            ("e1", o, "Control", "Aggro", opp, LAST),  # mirrored seat: Control has no Wear
        ]
    # mirrors and Unknown never count
    matches += [
        ("e1", "a0", "Aggro", "Aggro", "W", LAST),
        ("e1", "a1", "Aggro", "Unknown", "W", LAST),
    ]
    # a card on too few matches (2 < 3) is dropped
    cards += [("e1", "a0", "side", "Pyroblast", 1), ("e1", "a1", "side", "Pyroblast", 1)]
    _tables(con, decks, cards, matches)
    dbt_run(con, VARS, select=["sideboard_matchup_lift"])
    got = rows(con, "from marts.sideboard_matchup_lift")
    assert len(got) == 1
    r = got[0]
    assert (r["archetype"], r["opponent_archetype"], r["card_name"]) == ("Aggro", "Control", "Wear")
    assert (r["matches_with"], r["matches_without"]) == (6, 5)
    lift, se, lb, ub = ref.sideboard_lift(
        [score[x] for x in with_results], [score[x] for x in without_results]
    )
    assert r["win_rate_with"] == pytest.approx(4.5 / 6)
    assert r["win_rate_without"] == pytest.approx(1.5 / 5)
    assert r["lift"] == pytest.approx(lift)
    assert r["lift_se"] == pytest.approx(se)
    assert (r["lift_lb"], r["lift_ub"]) == (pytest.approx(lb), pytest.approx(ub))


def test_matchup_lift_needs_matches_without_the_card(con):
    # everyone boards Wear: nothing to compare against, so no row
    decks = [("e1", f"a{i}", "Aggro", LAST) for i in range(5)]
    cards = [("e1", f"a{i}", "side", "Wear", 2) for i in range(5)]
    matches = [("e1", f"a{i}", "Aggro", "Control", "W", LAST) for i in range(5)]
    _tables(con, decks, cards, matches)
    dbt_run(con, VARS, select=["sideboard_matchup_lift"])
    assert rows(con, "from marts.sideboard_matchup_lift") == []
