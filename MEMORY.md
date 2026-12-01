# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-01_

## State
- Pipeline merged (PRs #1–#7): TopDeck ingest → raw → staging → intermediate → marts, CLI, CI,
  daily ingest with diagnostics (row counts, redacted shape, `check` gate). DuckDB pinned 1.5.6.
- Secrets `TOPDECK_API_KEY` and `MOTHERDUCK_TOKEN` are set. The repo is **public** (D13).
- TopDeck: field names mostly confirmed (D04). Standings name/id now requested via `columns`
  (confirmed working). Rate-limited at about 6 burst requests, so ingest is paced 12s apart (PR #7).
  The `days=60` re-backfill after PR #7 **hasn't been run yet**.
- **PR #8 (open): second source, MTGODecklistCache (Jiliac fork), D15.** Melee.gg + MTGO +
  GetPaird + CardsRealm, about 98% of Melee matches with both decks (vs ~1% on TopDeck).
  Per-source staging (`stg_topdeck__*`, `stg_decklistcache__*`) unioned in `int_*`; paper + MTGO
  pooled; MTGO Leagues excluded from share by default (`include_leagues`), **pending the
  owner's OK** (metric change).
- Merge autonomy is per session: ask at session start (see CLAUDE.md).
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored, decisions D01–D15.

## Open threads
1. After PR #8 merges: run `daily-ingest` with **days=60** (backfills TopDeck with names and
   lands about 60 days of cache data). Read the step log: per-source row counts, `check`, report.
2. With real cache data, **Unknown share will likely be high.** Archetype rules are guesses
   (`UNSURE:`), and now there's enough data to tune them. Worst first: Eldrazi Bloodchief Combo
   (combo card unknown), Izzet Affinity, Esper Reanimator, Domain Aggro, Boros Ponza, Azorius Control.
3. TopDeck `eventData` keys unconfirmed (low priority).

## Next ideas (not started)
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- "Any-of" support in archetype rules.
- mtglog integration and the Meta Optimizer app as mart consumers.
