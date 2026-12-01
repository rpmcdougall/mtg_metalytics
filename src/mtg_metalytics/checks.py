"""Post-build data-quality checks.

A model can build "successfully" while a mis-guessed API field silently yields NULLs or zero rows.
These checks catch that and fail CI/the workflow. Each check is one SQL query returning a number,
compared to a threshold. ERROR fails the run; WARN is printed only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import duckdb

Severity = Literal["error", "warn"]

# (name, severity, sql returning one number, predicate on that number, explanation on failure)
# Each check is skipped (not failed) when raw.tournaments is empty: an empty window is not a bug.
CHECKS: list[tuple[str, Severity, str, str, str]] = [
    (
        "stg_topdeck__tournaments matches raw",
        "error",
        "select (select count(*) from staging.stg_topdeck__tournaments)"
        " - (select count(distinct tournament_id) from raw.tournaments)",
        "== 0",
        "staging lost or duplicated tournaments",
    ),
    (
        "tournaments missing start_at",
        "error",
        "select count(*) from staging.stg_topdeck__tournaments where start_at is null",
        "== 0",
        "startDate field guess is wrong (TODO(api) in stg_topdeck__tournaments)",
    ),
    (
        "standings rows",
        "error",
        "select count(*) from staging.stg_topdeck__standings",
        "> 0",
        "standings array not found (TODO(api) in stg_topdeck__standings)",
    ),
    (
        "standings missing player_key",
        "error",
        "select count(*) from staging.stg_topdeck__standings where player_key is null",
        "== 0",
        "standings name/id field guesses are wrong",
    ),
    (
        "public decklist share",
        "error",
        "select coalesce(avg(has_decklist::int), 0) from staging.stg_topdeck__standings",
        "> 0",
        "no deckObj.Mainboard found - deck field guess is wrong (stg_topdeck__standings)",
    ),
    (
        "decklist card rows",
        "error",
        "select count(*) from staging.stg_topdeck__decklists",
        "> 0",
        "deckObj parsed but produced no cards (TODO(api) in stg_topdeck__decklists)",
    ),
    (
        "match rows",
        "error",
        "select count(*) from staging.stg_topdeck__matches",
        "> 0",
        "rounds/tables not found or no table had a winner (TODO(api) in stg_topdeck__matches)",
    ),
    (
        "W/L balance (mirrored rows)",
        "error",
        "select count(*) filter (where result = 'W') - count(*) filter (where result = 'L')"
        " from staging.stg_topdeck__matches",
        "== 0",
        "winner attribution is broken: wins and losses should mirror exactly",
    ),
    (
        "match players found in standings",
        "warn",
        "select coalesce(avg((s.player_key is not null)::int), 0)"
        " from staging.stg_topdeck__matches m left join staging.stg_topdeck__standings s"
        " using (tournament_id, player_key)",
        ">= 0.9",
        "player keys differ between rounds and standings (id vs name?)",
    ),
    (
        "draw share of match rows",
        "warn",
        "select coalesce(avg((result = 'D')::int), 0) from staging.stg_topdeck__matches",
        "<= 0.2",
        "suspiciously many draws - winner field may not mean what we think",
    ),
    (
        "Unknown archetype share",
        "warn",
        "select coalesce(avg((archetype = 'Unknown')::int), 0)"
        " from intermediate.int_deck_archetypes",
        "<= 0.5",
        "most decks unclassified - archetype rules need work (or card names don't match)",
    ),
    (
        "matchup pairs with data",
        "warn",
        "select count(*) from marts.matchup_matrix",
        "> 0",
        "no archetype-vs-archetype matches - check classification and match joins",
    ),
]


@dataclass
class CheckResult:
    name: str
    severity: Severity
    value: float | None
    rule: str
    passed: bool
    hint: str


def _ok(value: float, rule: str) -> bool:
    op, _, threshold = rule.partition(" ")
    t = float(threshold)
    return {
        "==": value == t,
        ">": value > t,
        ">=": value >= t,
        "<=": value <= t,
    }[op]


def run_checks(con: duckdb.DuckDBPyConnection) -> list[CheckResult]:
    raw = con.execute("select count(*) from raw.tournaments").fetchone()[0]
    results = []
    for name, severity, sql, rule, hint in CHECKS:
        if raw == 0:
            results.append(CheckResult(name, severity, None, rule, True, "skipped: raw is empty"))
            continue
        try:
            value = float(con.execute(sql).fetchone()[0])
            results.append(CheckResult(name, severity, value, rule, _ok(value, rule), hint))
        except duckdb.Error as e:
            results.append(CheckResult(name, "error", None, rule, False, f"query failed: {e}"))
    return results


def format_results(results: list[CheckResult]) -> str:
    lines = []
    for r in results:
        status = "PASS" if r.passed else ("FAIL" if r.severity == "error" else "WARN")
        value = "-" if r.value is None else f"{r.value:g}"
        line = f"[{status}] {r.name}: {value} (want {r.rule})"
        if not r.passed or r.value is None:
            line += f" -> {r.hint}"
        lines.append(line)
    return "\n".join(lines)


def has_errors(results: list[CheckResult]) -> bool:
    return any(not r.passed and r.severity == "error" for r in results)
