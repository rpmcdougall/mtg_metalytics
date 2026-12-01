# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-01_

## State
- Pipeline live with two sources (TopDeck API + MTGODecklistCache), daily ingest 09:17 UTC,
  MotherDuck, `check` gate. PRs #1–#13 merged; decisions D01–D19. See
  `memory/checkpoint-2026-12-01-sleeper-redesign.md` for this session's detail.
- Marts: field = paper-only (D17), event- and week-capped shares (D19); matchups pooled; ev_top6
  with 95% bands and is_sleeper needing LB > 50% (D18).
- **Modern ban 2026-11-30: Basking Broodscale + Malevolent Rumble** (owner-reported). Not yet
  modelled: marts still include Eldrazi Bloodchief Combo, which is now dead.
- Merge autonomy is per session: ask at session start (see CLAUDE.md).
- The repo is **public** (D13): never log player names or ids.
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored.

## Open threads
1. **Owner's goal:** find lower-tier decks (rare now or faded) well positioned for meta shifts.
   The owner tracks A/B tier manually.
2. **Next: Phase 1 sleeper redesign, awaiting owner OK** (it changes metric definitions): banlist
   seed, dead/affected archetypes, `matchup_window_days` 180 vs `field_window_days` 60, post-ban
   field. Then Phase 2 (labels, faded signal, 12-month backfill), Phase 3 (shrinkage), and
   Phase 4: MotherDuck dashboards ("Dives") on the marts (owner request).
   Full plan in the checkpoint.
3. Report ordering: archetypes with no matchup data (Boros Ponza, Colorless Eldrazi) sort above real
   ones because their zero-variance 50% lower bound looks good. Fix the sort (display only).
4. Archetype names: "Dimir Frog" confirmed; Colorless Eldrazi, Eldrazi Ramp, Izzet Affinity b/c,
   Azorius vs Jeskai Control, Boros vs Gruul Ponza are plausible but unconfirmed. Post-ban, the
   Eldrazi rules may need revisiting (where do former Bloodchief players go?).
5. TopDeck `eventData` keys unconfirmed (low priority).

## Next ideas (not started)
- Top-N membership uncertainty (near-ties swap members); event/pilot clustering in variance.
- mtglog integration for an online field view (MTGO top-32 shares overweight winners, D17).
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- mtglog integration and the Meta Optimizer app as mart consumers.
