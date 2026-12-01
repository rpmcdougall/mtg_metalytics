# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-01_

## State
- Pipeline built and merged (PR #1): ingest → raw → staging → intermediate → marts, CLI, CI, daily
  ingest workflow. 35 offline tests.
- PR #2 merged: DuckDB pinned to 1.5.6 for MotherDuck (D10).
- Repo secrets `TOPDECK_API_KEY` and `MOTHERDUCK_TOKEN` are set (owner, 2026-12-01).
- The first `daily-ingest` run failed at the MotherDuck connect (fixed by PR #2). **No real data
  has been ingested yet.**
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored, decision log D01–D12.

## Open threads
1. **Re-run `daily-ingest` with days=60** and read the logs. Expected failure points: the guessed
   TopDeck field names (D04, `TODO(api)` in `models/staging/`). Hypothesis, not confirmed.
2. After real data lands: save a trimmed real response as a fixture, fix staging, resolve D04.
3. Archetype rules marked `UNSURE:` need the owner's review, worst first: Eldrazi Bloodchief Combo
   (no combo card known), Izzet Affinity, Esper Reanimator, Domain Aggro, Boros Ponza, Azorius Control.
4. Text/URL-only decklists (no `deckObj`) are skipped. Check how common they are in real data.

## Next ideas (not started)
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- "Any-of" support in archetype rules.
- mtglog integration and the Meta Optimizer app as mart consumers.
