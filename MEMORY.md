# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-01_

## State
- Pipeline live with two sources (TopDeck API + MTGODecklistCache), daily ingest 09:17 UTC,
  MotherDuck, `check` gate. PRs #1–#18; decisions D01–D21. See
  `memory/checkpoint-2026-12-01-sleeper-redesign.md` for this session's detail.
- Marts: field = paper-only (D17), event- and week-capped shares (D19); matchups pooled; ev_top6
  with 95% bands and is_sleeper needing LB > 50% (D18).
- **Modern ban 2026-11-30: Basking Broodscale + Malevolent Rumble** (owner-reported), now modelled
  (PR #16, D20): `seeds/banlist.csv`, Bloodchief dead and excluded from the post-ban field, and a
  `banned_card_pct` caveat (Amulet 73%). Matchup window 180d, field 60d.
- Merge autonomy is per session: ask at session start (see CLAUDE.md). Granted for 2026-12-03.
- The repo is **public** (D13): never log player names or ids.
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored.

## Open threads
1. **Owner's goal:** find lower-tier decks (rare now or faded) well positioned for meta shifts.
   The owner tracks A/B tier manually.
2. **Phase 2 done** (D21, PRs #17–#18): 365-day history, `meta_share_monthly`, `sleeper_label`
   (faded & positioned / rising / rare & strong), projected-meta EV, report labels.
   **Next: Phase 3**, Bayesian shrinkage of matchups (rare decks), then **Phase 4**, MotherDuck
   Dives with the label thresholds and windows as dashboard filters (owner request). Check the
   first real "faded" results after the 365-day backfill, and the monthly Unknown check.
3. Archetype names: "Dimir Frog" confirmed; Colorless Eldrazi, Eldrazi Ramp, Izzet Affinity b/c,
   Azorius vs Jeskai Control, Boros vs Gruul Ponza are plausible but unconfirmed. Post-ban, the
   Eldrazi rules may need revisiting (where do former Bloodchief players go?).
4. TopDeck `eventData` keys unconfirmed (low priority).

## Next ideas (not started)
- Top-N membership uncertainty (near-ties swap members); event/pilot clustering in variance.
- mtglog integration for an online field view (MTGO top-32 shares overweight winners, D17).
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- mtglog integration and the Meta Optimizer app as mart consumers.
