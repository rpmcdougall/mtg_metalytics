from tests.conftest import rows


def test_stg_tournaments(built):
    got = rows(built, "from staging.stg_topdeck__tournaments order by tournament_id")
    assert [r["tournament_id"] for r in got] == ["fixture-modern-001", "fixture-modern-002"]
    assert got[0]["swiss_rounds"] == 3 and got[0]["top_cut"] == 4 and got[0]["player_count"] == 6
    assert str(got[0]["start_week"]) == "2026-11-02"  # ISO week starts Monday


def test_stg_standings_keys_and_decklist_flag(built):
    got = {r["player_name"]: r for r in rows(built, "from staging.stg_topdeck__standings")}
    assert len(got) == 9
    assert got["Erin"]["player_key"] == "Erin"  # guest without id -> keyed by name
    assert got["Alice"]["player_key"] == "u1"
    assert got["Alice"]["standing"] == 1 and got["Bob"]["standing"] == 2
    assert not got["Frank"]["has_decklist"]
    assert sum(r["has_decklist"] for r in got.values()) == 8


def test_stg_decklists_parsing(built):
    cards = rows(
        built, "from staging.stg_topdeck__decklists where tournament_id = 'fixture-modern-001'"
    )
    by = {(r["player_key"], r["board"], r["card_key"]): r["copies"] for r in cards}
    # DFC: full name kept, key normalised to the front face
    assert by[("u1", "main", "ajani, nacatl pariah")] == 3
    assert by[("u1", "side", "blood moon")] == 3
    # bare-integer card value is accepted
    assert by[("u3", "main", "urza's saga")] == 4
    # empty sideboard yields no rows; no-decklist player yields nothing
    assert not [r for r in cards if r["player_key"] == "u3" and r["board"] == "side"]
    assert not [r for r in cards if r["player_key"] == "u6"]


def test_stg_matches(built):
    m = rows(built, "from staging.stg_topdeck__matches where tournament_id = 'fixture-modern-001'")
    # 4 rounds: R1 3 tables, R2 3 (+bye dropped), R3 2 (+unfinished dropped), Top4 1 -> 9 x 2
    assert len(m) == 18
    assert not [r for r in m if r["player_name"] == "Bye Player"]
    key = {(r["round_label"], r["player_name"]): r for r in m}
    assert key[("1", "Carol")]["result"] == "D" and key[("1", "Dave")]["result"] == "D"
    # winner given by name only (no winner_id)
    assert key[("3", "Alice")]["result"] == "W" and key[("3", "Dave")]["result"] == "L"
    # guest winner by name
    assert key[("2", "Erin")]["result"] == "W" and key[("2", "Erin")]["player_key"] == "Erin"
    assert key[("Top 4", "Alice")]["is_top_cut"] and key[("Top 4", "Alice")]["round_number"] is None


def test_stg_matches_results_are_mirrored(built):
    unbalanced = built.execute("""
        select count(*) from staging.stg_topdeck__matches a
        join staging.stg_topdeck__matches b
          on a.tournament_id = b.tournament_id and a.round_label = b.round_label
         and a.player_key = b.opponent_key and a.opponent_key = b.player_key
        where not ((a.result = 'W' and b.result = 'L') or (a.result = 'L' and b.result = 'W')
                   or (a.result = 'D' and b.result = 'D'))
    """).fetchone()[0]
    assert unbalanced == 0
