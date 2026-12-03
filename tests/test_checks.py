import json

from mtg_metalytics import checks, ingest, runner
from tests.conftest import FIXTURE_VARS, TOURNAMENTS_JSON


def _by_name(results):
    return {r.name: r for r in results}


def test_fixture_passes_all_error_checks(built):
    results = checks.run_checks(built)
    assert not checks.has_errors(results), checks.format_results(results)
    got = _by_name(results)
    assert got["topdeck: match rows"].value == 22
    assert got["topdeck: W/L balance (mirrored rows)"].value == 0


def test_wrong_field_names_fail_loudly(con):
    # Simulate the API using different field names than we guessed.
    data = json.loads(TOURNAMENTS_JSON.read_text())
    for t in data:
        t["players"] = t.pop("standings")
        t["matches"] = t.pop("rounds")
    ingest.land_raw(con, data)
    runner.run(con, FIXTURE_VARS)  # builds "successfully"...
    results = checks.run_checks(con)  # ...but the checks catch it
    assert checks.has_errors(results)
    failed = {r.name for r in results if not r.passed and r.severity == "error"}
    assert {
        "topdeck: standings rows",
        "topdeck: match rows",
        "topdeck: decklist card rows",
    } <= failed
    out = checks.format_results(results)
    assert "[FAIL] topdeck: standings rows" in out and "stg_topdeck__standings" in out


def test_missing_deckobj_is_an_error(con):
    data = json.loads(TOURNAMENTS_JSON.read_text())
    for t in data:
        for s in t["standings"]:
            s.pop("deckObj", None)
    ingest.land_raw(con, data)
    runner.run(con, FIXTURE_VARS)
    failed = {r.name for r in checks.run_checks(con) if not r.passed}
    assert "topdeck: public decklist share" in failed


def test_empty_raw_skips_everything(con):
    runner.run(con, FIXTURE_VARS)
    results = checks.run_checks(con)
    assert not checks.has_errors(results)
    assert all(r.value is None for r in results)


def test_threshold_rules():
    assert checks._ok(0, "== 0") and not checks._ok(1, "== 0")
    assert checks._ok(0.95, ">= 0.9") and not checks._ok(0.5, ">= 0.9")
    assert checks._ok(0.1, "<= 0.2") and checks._ok(3, "> 0")


def test_cache_checks_skipped_when_cache_empty(built):
    res = {r.name: r for r in checks.run_checks(built)}
    assert res["decklistcache: match rows"].value is None
    assert res["decklistcache: match rows"].passed
    assert res["topdeck: match rows"].value == 22


def test_both_sources_pass(built_all):
    results = checks.run_checks(built_all)
    assert not checks.has_errors(results), checks.format_results(results)
    res = {r.name: r for r in results}
    assert res["decklistcache: match rows"].value > 0
    assert res["decklistcache: matches with both decks known"].value >= 0.5


def test_broken_cache_rounds_fail(con):
    import copy
    from datetime import date

    from mtg_metalytics import decklistcache as dc
    from tests.conftest import FIXTURES

    files = []
    for f in dc.iter_files(FIXTURES / "decklistcache", date(2026, 1, 1), date(2026, 12, 31)):
        p = copy.deepcopy(f.payload)
        p["Pairings"] = p.pop("Rounds")  # simulate an upstream schema change
        files.append(dc.CacheFile(f.tournament_id, f.source, f.event_date, p))
    dc.land(con, files)
    runner.run(con, FIXTURE_VARS)
    failed = {r.name for r in checks.run_checks(con) if not r.passed and r.severity == "error"}
    assert "decklistcache: match rows" in failed
    assert not any(n.startswith("topdeck:") for n in failed)  # TopDeck is empty -> skipped


def test_monthly_unknown_check_runs(built_all):
    res = {r.name: r for r in checks.run_checks(built_all)}
    r = res["all: worst monthly Unknown share (reliable months)"]
    assert r.value is not None and r.passed  # fixture months are below min_month_decks -> 0
