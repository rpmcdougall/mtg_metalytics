import json

from mtg_metalytics import checks, ingest, runner
from tests.conftest import FIXTURE_VARS, TOURNAMENTS_JSON


def _by_name(results):
    return {r.name: r for r in results}


def test_fixture_passes_all_error_checks(built):
    results = checks.run_checks(built)
    assert not checks.has_errors(results), checks.format_results(results)
    got = _by_name(results)
    assert got["match rows"].value == 22
    assert got["W/L balance (mirrored rows)"].value == 0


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
    assert {"standings rows", "match rows", "decklist card rows"} <= failed
    out = checks.format_results(results)
    assert "[FAIL] standings rows" in out and "TODO(api)" in out


def test_missing_deckobj_is_an_error(con):
    data = json.loads(TOURNAMENTS_JSON.read_text())
    for t in data:
        for s in t["standings"]:
            s.pop("deckObj", None)
    ingest.land_raw(con, data)
    runner.run(con, FIXTURE_VARS)
    failed = {r.name for r in checks.run_checks(con) if not r.passed}
    assert "public decklist share" in failed


def test_empty_raw_skips_everything(con):
    runner.run(con, FIXTURE_VARS)
    results = checks.run_checks(con)
    assert not checks.has_errors(results)
    assert all(r.value is None for r in results)


def test_threshold_rules():
    assert checks._ok(0, "== 0") and not checks._ok(1, "== 0")
    assert checks._ok(0.95, ">= 0.9") and not checks._ok(0.5, ">= 0.9")
    assert checks._ok(0.1, "<= 0.2") and checks._ok(3, "> 0")
