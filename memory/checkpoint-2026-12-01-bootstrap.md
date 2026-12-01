# Checkpoint 2026-12-01: bootstrap

## What changed
- PR #1: full MVP pipeline (TopDeck ingest, dbt-shaped runner, staging/intermediate/marts,
  sleeper report, CI, daily ingest workflow, README, CLAUDE.md).
- PR #2: DuckDB 2.0.1 → 1.5.6 (MotherDuck compatibility); parenthesised `->>` comparisons.
- PR #3: vendored skills, global instructions, decision log, expanded CLAUDE.md, memory files,
  `.claude/settings.json` guard rails.

## Decisions
D01–D12 in `docs/decisions.md`. D04 (API shape) is provisional.

## Bugs and pitfalls found
- `qualify` in the same SELECT as `unnest` filters *after* unnesting. Dedupe in a separate CTE first.
- Wilson lower bound came out at -3e-17 when p = 0; clamped with `greatest(0, …)`.
- MotherDuck's extension rejects DuckDB 2.0.x.
- DuckDB 1.5 parses `a = j ->> 'k'` as `(a = j) ->> 'k'`.
- `with recursive` must sit on the first CTE of the statement.
- Cloud sessions: topdeck.gg is blocked, the Actions secrets API is blocked, force-push is blocked.

## Roadmap impact
Nothing is validated against real data yet. The next milestone is a green `daily-ingest` run with
the staging field names confirmed.
