import json

from mtg_metalytics.shape import describe
from tests.conftest import TOURNAMENTS_JSON

# Things that identify people or events and must never appear in (public) Actions logs.
PII = [
    "Alice",
    "Bob",
    "Carol",
    "Erin",
    "Gina",
    "u1",
    "u10",
    "moxfield",
    "Fixture Modern",
    "Minneapolis",
    "fixture-modern-001",
]


def _payloads(copies=3):
    # repeat the fixture so field names clear the "recurring key" threshold
    return json.loads(TOURNAMENTS_JSON.read_text()) * copies


def test_shape_shows_structure():
    out = describe(_payloads())
    for path in [
        "$.standings[].deckObj.Mainboard.{*}.count",
        "$.rounds[].tables[].winner_id",
        "$.rounds[].tables[].players[].name",
        "$.startDate",
    ]:
        assert path in out, path
    assert "'Draw'" in out  # sentinel winner values are shown
    assert "'Top 4'" in out  # round labels are shown


def test_shape_never_leaks_personal_values():
    out = describe(_payloads())
    for s in PII:
        assert s not in out, s


def test_card_names_are_collapsed():
    out = describe(_payloads())
    assert "Guide of Souls" not in out and "{*}" in out


def _with_player_map(players_per_event):
    import copy

    payloads = [copy.deepcopy(p) for p in _payloads()]
    for p, players in zip(payloads, players_per_event, strict=True):
        p["seatByPlayer"] = {name: i for i, name in enumerate(players)}
    return payloads


def test_name_keyed_dict_is_not_printed():
    # hypothetical field keyed by player name (no spaces), different players per event
    out = describe(
        _with_player_map(
            [
                ["Alice", "Bob"],
                ["Zed", "Yan"],
                ["Xia", "Wes"],
                ["Val", "Uma"],
                ["Tom", "Sal"],
                ["Rio", "Quin"],
            ]
        )
    )
    for name in ["Alice", "Bob", "Zed", "Quin"]:
        assert name not in out, name
    assert "$.seatByPlayer.{*}" in out


def test_regular_player_key_is_not_printed():
    # a regular who appears at every event, among a rotating field
    events = [["Regular", f"Guest{i}a", f"Guest{i}b", f"Guest{i}c"] for i in range(6)]
    out = describe(_with_player_map(events))
    assert "Regular" not in out and "Guest" not in out


def test_ids_are_not_used_as_numeric_examples():
    out = describe([{"id": 123456, "playerId": 98765, "wins": 3}] * 3)
    assert "123456" not in out and "98765" not in out and "'3'" in out
