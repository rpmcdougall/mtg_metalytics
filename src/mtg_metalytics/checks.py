"""Post-build data-quality checks.

A model can build "successfully" while a mis-guessed field silently yields NULLs or zero rows, or
while an upstream scraper quietly stops publishing. These checks catch that. Each check is one
SQL query returning a number, compared to a threshold. ERROR fails the run; WARN is printed only.

Each check names the raw table it depends on (`guard`) and is skipped while that table is empty:
an empty source is not a bug (e.g. a fresh database, or a source that isn't configured).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import duckdb

Severity = Literal["error", "warn"]

TOPDECK = "raw.tournaments"
CACHE = "raw.cache_tournaments"
EXT = "raw.ext_report"


@dataclass(frozen=True)
class Check:
    name: str
    severity: Severity
    guard: str  # raw table that must be non-empty for the check to run
    sql: str  # returns one number
    rule: str  # "<op> <threshold>"
    hint: str  # shown on failure


def _per_source(prefix: str, guard: str, stg: str, raw_count_sql: str, hint_model: str):
    """Checks that apply to every source, against that source's staging models."""
    return [
        Check(
            f"{prefix}: tournaments match raw",
            "error",
            guard,
            f"select (select count(*) from staging.{stg}__tournaments) - ({raw_count_sql})",
            "== 0",
            "staging lost or duplicated tournaments",
        ),
        Check(
            f"{prefix}: standings rows",
            "error",
            guard,
            f"select count(*) from staging.{stg}__standings",
            "> 0",
            f"standings not found ({hint_model}__standings)",
        ),
        Check(
            f"{prefix}: standings missing player_key",
            "error",
            guard,
            f"select count(*) from staging.{stg}__standings where player_key is null",
            "== 0",
            "player name/id fields missing",
        ),
        Check(
            f"{prefix}: decklist card rows",
            "error",
            guard,
            f"select count(*) from staging.{stg}__decklists",
            "> 0",
            f"no cards parsed ({hint_model}__decklists)",
        ),
        Check(
            f"{prefix}: match rows",
            "error",
            guard,
            f"select count(*) from staging.{stg}__matches",
            "> 0",
            f"rounds/matches not found or none had a result ({hint_model}__matches)",
        ),
        Check(
            f"{prefix}: W/L balance (mirrored rows)",
            "error",
            guard,
            "select count(*) filter (where result = 'W') - count(*) filter (where result = 'L')"
            f" from staging.{stg}__matches",
            "== 0",
            "winner attribution is broken: wins and losses should mirror exactly",
        ),
        Check(
            f"{prefix}: match players found in standings",
            "warn",
            guard,
            "select coalesce(avg((s.player_key is not null)::int), 0)"
            f" from staging.{stg}__matches m left join staging.{stg}__standings s"
            " using (tournament_id, player_key)",
            ">= 0.9",
            "player keys differ between pairings and standings",
        ),
        Check(
            f"{prefix}: draw share of match rows",
            "warn",
            guard,
            f"select coalesce(avg((result = 'D')::int), 0) from staging.{stg}__matches",
            "<= 0.2",
            "suspiciously many draws - result parsing may be wrong",
        ),
    ]


CHECKS: list[Check] = [
    *_per_source(
        "topdeck",
        TOPDECK,
        "stg_topdeck",
        "select count(distinct tournament_id) from raw.tournaments",
        "stg_topdeck",
    ),
    Check(
        "topdeck: tournaments missing start_at",
        "error",
        TOPDECK,
        "select count(*) from staging.stg_topdeck__tournaments where start_at is null",
        "== 0",
        "startDate field missing (stg_topdeck__tournaments)",
    ),
    Check(
        "topdeck: public decklist share",
        "error",
        TOPDECK,
        "select coalesce(avg(has_decklist::int), 0) from staging.stg_topdeck__standings",
        "> 0",
        "no deckObj.Mainboard found (stg_topdeck__standings)",
    ),
    *_per_source(
        "decklistcache",
        CACHE,
        "stg_decklistcache",
        "select count(distinct tournament_id) from raw.cache_tournaments",
        "stg_decklistcache",
    ),
    Check(
        "decklistcache: days since newest event",
        "warn",
        CACHE,
        "select date_diff('day', max(event_date), current_date) from raw.cache_tournaments",
        "<= 7",
        "the community scraper may have stopped (check the cache repo's commits)",
    ),
    Check(
        "decklistcache: matches with both decks known",
        "warn",
        CACHE,
        "select coalesce(avg((a.player_key is not null and b.player_key is not null)::int), 0)"
        " from staging.stg_decklistcache__matches m"
        " left join (select * from staging.stg_decklistcache__standings where has_decklist) a"
        "   on a.tournament_id = m.tournament_id and a.player_key = m.player_key"
        " left join (select * from staging.stg_decklistcache__standings where has_decklist) b"
        "   on b.tournament_id = m.tournament_id and b.player_key = m.opponent_key",
        ">= 0.5",
        "decklist coverage of paired matches dropped (was ~98% on Melee in Nov 2026)",
    ),
    # Pooled, all sources
    Check(
        "all: Unknown archetype share",
        "warn",
        "any",
        "select coalesce(avg((archetype = 'Unknown')::int), 0)"
        " from intermediate.int_deck_archetypes",
        "<= 0.5",
        "most decks unclassified - archetype rules need work (or card names don't match)",
    ),
    Check(
        "all: worst monthly Unknown share (reliable months)",
        "warn",
        "any",
        "select coalesce(max(share), 0) from marts.meta_share_monthly"
        " where platform = 'all' and archetype = 'Unknown' and is_reliable",
        "<= 0.5",
        "rules (tuned on recent lists) miss older months - 'faded' signals there are weak",
    ),
    Check(
        "all: sideboard card rows",
        "warn",
        "any",
        "select count(*) from marts.sideboard_cards",
        "> 0",
        "no sideboard cards parsed - check the 'side' board in staging decklists (D26)",
    ),
    Check(
        "all: scoring results in meta_power",
        "warn",
        "any",
        "select count(*) from marts.meta_power",
        "> 0",
        "no deck earned finish points - check standings and event_type in staging (D28)",
    ),
    Check(
        "all: decklist cards with a Scryfall colour",
        "warn",
        "any",
        "select coalesce(avg((c.card_key is not null)::int), 1)"
        " from intermediate.int_decklists l"
        " left join intermediate.int_card_colors c using (card_key)",
        ">= 0.99",
        "card colour seed stale or names don't match: run `metalytics refresh-card-colors` (D27)",
    ),
    # External reports (D29)
    Check(
        "reports: report decks missing from seeds/deck_alias.csv",
        "warn",
        EXT,
        "select count(distinct s.source || '/' || s.source_deck)"
        " from staging.stg_ext__deck_stats s"
        " left join seeds.deck_alias a on a.source = s.source and a.source_deck = s.source_deck"
        " where s.metric = 'share' and s.deck_level = 'deck' and a.source_deck is null",
        "== 0",
        "a report named a new deck: add it to seeds/deck_alias.csv (`metalytics check` lists it)",
    ),
    Check(
        "reports: deck rows parsed from the newest report",
        "warn",
        EXT,
        "select count(*) from staging.stg_ext__deck_stats where metric = 'share' and report_id ="
        " (select report_id from staging.stg_ext__reports order by published_at desc limit 1)",
        "> 0",
        "the newest post has no stats lines: the report layout may have changed (reports.py)",
    ),
    Check(
        "all: matchup pairs with data",
        "warn",
        "any",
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
    counts = {
        t: con.execute(f"select count(*) from {t}").fetchone()[0] for t in (TOPDECK, CACHE, EXT)
    }
    counts["any"] = counts[TOPDECK] + counts[CACHE]
    results = []
    for c in CHECKS:
        if counts[c.guard] == 0:
            results.append(
                CheckResult(c.name, c.severity, None, c.rule, True, f"skipped: {c.guard} empty")
            )
            continue
        try:
            value = float(con.execute(c.sql).fetchone()[0])
            results.append(
                CheckResult(c.name, c.severity, value, c.rule, _ok(value, c.rule), c.hint)
            )
        except duckdb.Error as e:
            results.append(CheckResult(c.name, "error", None, c.rule, False, f"query failed: {e}"))
    return results


def unmapped_report_decks(con: duckdb.DuckDBPyConnection) -> list[str]:
    """'source/deck' names that external reports use but seeds/deck_alias.csv doesn't list.
    Deck names only (no player data), so safe for the public log."""
    try:
        return [
            r[0]
            for r in con.execute(
                "select distinct s.source || '/' || s.source_deck"
                " from staging.stg_ext__deck_stats s"
                " left join seeds.deck_alias a"
                "   on a.source = s.source and a.source_deck = s.source_deck"
                " where s.metric = 'share' and s.deck_level = 'deck' and a.source_deck is null"
                " order by 1"
            ).fetchall()
        ]
    except duckdb.Error:
        return []  # models not built yet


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
