# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-01_

## State
- Pipeline built and merged (PR #1): ingest → raw → staging → intermediate → marts, CLI, CI, daily
  ingest workflow. 35 offline tests.
- PR #2 merged: DuckDB pinned to 1.5.6 for MotherDuck (D10).
- Repo secrets `TOPDECK_API_KEY` and `MOTHERDUCK_TOKEN` are set (owner, 2026-12-01).
- `daily-ingest` runs work end to end (MotherDuck, TopDeck auth, 51 tournaments landed).
  The 2026-12-01 19:26 run's `check` caught: standings have **no name/id** (player_key NULL →
  0 matches joined → 100% Unknown). The fix requests `columns` (PR #6). **After merge: backfill
  `days=60`**, because rows already landed lack names and incremental only re-pulls 7 days.
- Only about 5–11% of standings have public decklists (D14). Matchup data will be very thin.
- PR #4 (merged): `metalytics check` (data-quality gate), `inspect-raw` (redacted shape), row counts
  on build, report printed to the step log (job summaries aren't visible in the mobile app).
- Merge autonomy is per session: ask at session start (see CLAUDE.md).
- The repo is **public**, so logs are public (D13).
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored, decision log D01–D14.

## Open threads
1. Merge PR #6, then run `daily-ingest` with **days=60**. Read `check`: if TopDeck rejects a
   column name, the error body will be in the ingest log.
2. D04 is mostly confirmed. Remaining: standings name/id (via `columns`), eventData keys.
3. Archetype rules marked `UNSURE:` need the owner's review, worst first: Eldrazi Bloodchief Combo
   (no combo card known), Izzet Affinity, Esper Reanimator, Domain Aggro, Boros Ponza, Azorius Control.
4. **Decide D14 (decklist coverage).** Also: 51 Modern events in 60 days is thin. Expect most matchups under min_matches (they fall back
   to 0.5). Consider a longer backfill or lowering `min_matches` once real coverage is known.

## Next ideas (not started)
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- "Any-of" support in archetype rules.
- mtglog integration and the Meta Optimizer app as mart consumers.
