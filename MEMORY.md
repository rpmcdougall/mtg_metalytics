# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-01_

## State
- Pipeline built and merged (PR #1): ingest → raw → staging → intermediate → marts, CLI, CI, daily
  ingest workflow. 35 offline tests.
- PR #2 merged: DuckDB pinned to 1.5.6 for MotherDuck (D10).
- Repo secrets `TOPDECK_API_KEY` and `MOTHERDUCK_TOKEN` are set (owner, 2026-12-01).
- 2nd `daily-ingest` run (2026-12-01, days=60) **succeeded**: MotherDuck connect OK, TopDeck auth
  and request body OK, **51 tournaments** landed, one 429 recovered by retry, all models built.
  **Unconfirmed:** whether the guessed field names parsed anything (no row counts in that run).
- PR #4 (merged): `metalytics check` (data-quality gate), `inspect-raw` (redacted shape), row counts
  on build, report printed to the step log (job summaries aren't visible in the mobile app).
- Merge autonomy is per session: ask at session start (see CLAUDE.md).
- The repo is **public**, so logs are public (D13).
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored, decision log D01–D12.

## Open threads
1. **Run `daily-ingest` after PR #4 merges** and read the step log: row counts from `build`,
   the redacted shape from `inspect-raw`, and the result of `check`. Fix staging against the shape (D04).
2. After real data lands: save a trimmed real response as a fixture, fix staging, resolve D04.
3. Archetype rules marked `UNSURE:` need the owner's review, worst first: Eldrazi Bloodchief Combo
   (no combo card known), Izzet Affinity, Esper Reanimator, Domain Aggro, Boros Ponza, Azorius Control.
4. 51 Modern events in 60 days is thin. Expect most matchups under min_matches (they fall back
   to 0.5). Consider a longer backfill or lowering `min_matches` once real coverage is known.
5. Text/URL-only decklists (no `deckObj`) are skipped. Check how common they are in real data.

## Next ideas (not started)
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- "Any-of" support in archetype rules.
- mtglog integration and the Meta Optimizer app as mart consumers.
