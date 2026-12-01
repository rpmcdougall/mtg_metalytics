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
- PR #8 merged: second source, MTGODecklistCache (D15). Leagues excluded from share (owner-approved).
- **First fully green real run (2026-12-01 21:53):** TopDeck 51 events with names joined;
  cache 242 Modern events (63 Melee, 174 MTGO, 5 GetPaird), about 19.7k matches, 97.7% with
  both decks known; 186 archetype pairs; most archetypes at 100% coverage.
- PR #10 merged: Dimir Midrange renamed Dimir Frog (owner-confirmed).
- PR #11 merged: paper-only field by default + meta_share_by_platform (D17).
- PR #12 merged: confidence bands on ev_top6; sleepers need lower bound > 50% (D18).
- PR #13 (open): event/week-capped field shares (D19), after the owner flagged Moonshadow as
  popular. Oct–Nov paper: Moonshadow 6.5% (top 6), Izzet Affinity the only sleeper (#8, 5.4%),
  Amulet's lower bound 49.8%. Open questions: share ceiling for the sleeper label? recency decay?
- PR #9 merged: archetype rule variants + rules tuned on real decks, Unknown 49% → 14% (D16).
- Merge autonomy is per session: ask at session start (see CLAUDE.md).
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored, decisions D01–D19.

## Open threads
1. Archetype names: "Dimir Frog" confirmed by the owner (midrange). Colorless Eldrazi, Eldrazi Ramp,
   Izzet Affinity b/c, Azorius vs Jeskai Control, Boros vs Gruul Ponza: owner says plausible,
   not confirmed. Revisit if real-world naming says otherwise.
2. The remaining 14% Unknown: smaller clusters (Swiftspear-only, DRC + Ragavan, Bowmasters-only,
   Teferi-only). Revisit when they grow.
3. TopDeck `eventData` keys unconfirmed (low priority).

## Next ideas (not started)
- Top-N membership uncertainty (near-ties swap members); event/pilot clustering in variance.
- mtglog integration for an online field view (MTGO top-32 shares overweight winners, D17).
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- mtglog integration and the Meta Optimizer app as mart consumers.
