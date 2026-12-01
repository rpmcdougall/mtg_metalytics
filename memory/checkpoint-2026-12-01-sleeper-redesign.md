# Checkpoint 2026-12-01 (evening): second source, field fixes, sleeper redesign

## What changed (PRs #8–#13, all merged)
- #8: second source, MTGODecklistCache (Jiliac fork): Melee + MTGO + GetPaird + CardsRealm (D15).
- #9: archetype rule variants; rules tuned on ~10.5k real decks; Unknown 49% → 14% (D16).
- #10: Dimir Midrange renamed Dimir Frog (owner-confirmed; midrange list).
- #11: field is paper-only by default (`field_platform`); matchups pooled; new mart `meta_share_by_platform` (D17).
- #12: confidence bands on ev_top6; is_sleeper needs lower bound > 50% (D18).
- #13: field shares cap each event's (128) and each week's (300) weight; `share_unweighted` kept (D19).

## Live report (paper field, before the ban)
Izzet Affinity is the only sleeper (#8, 5.5%). Rakdos Moonshadow is top 6 (popular and winning). Amulet Titan's lower bound is 49.7%.

## Owner's goal (restated 2026-12-01). Design to this.
Find **lower-tier** decks (the owner tracks A/B tier manually): **rare now, or faded from
popularity**, that are **well positioned for meta changes**. "Not in the top 6" alone is the
wrong test.

## NEW: Modern ban, 2026-11-30 (owner-reported)
**Basking Broodscale** and **Malevolent Rumble** banned.
- Eldrazi Bloodchief Combo: rule requires Broodscale → **dead** (it was 11–15% of the field).
- Rumble was played but isn't defining in: Golgari Yawgmoth 98%, **Amulet Titan 73%**, Eldrazi Ramp
  49%, Boros Ponza. These survive but their pre-ban results may flatter them.
- Session projection (paper field, Bloodchief removed, pre-ban matchups): top 6 = Esper Blink 13.0,
  Izzet Prowess 11.6, Azorius Control 8.2, Rakdos Moonshadow 7.3, Boros Energy 6.7, Domain 6.3.
  Low-share candidates vs top 6: Amulet 55.7% (51.8–59.6, Rumble caveat), Living End 54.0%
  (48.7–59.3), Eldrazi Tron 53.8% (48.2–59.4). Izzet Affinity 55.6% at 6.1% (B tier).

## Proposed next work: AWAITING OWNER OK (metric-definition change)
Phase 1:
1. `seeds/banlist.csv` (card_name, banned_on, notes), seeded with Broodscale + Rumble @ 2026-11-30.
2. Archetype **dead** if every variant of its rule requires a banned card → dropped from field and
   matchups. **Affected** if some decks used a banned card → kept, with a new `banned_card_pct`
   column in sleeper_score.
3. Split windows: `matchup_window_days` (180, so rare decks get games) vs `field_window_days`
   (60, weighted). Replaces the current single `window_days`. (Header-only seed CSVs load fine in
   DuckDB: 0 rows, VARCHAR columns.)
4. Post-ban field by default.
Phase 2: labels "rare & strong" (share < 3% and LB > 50%), "faded & positioned" (peak monthly
share ≥ 5% in the last 12 months and < 2% now), "rising"; EV vs the projected (replicator) meta;
backfill about 12 months of cache history (add a `source` input to the workflow; the cache
ingest supports `--days`).
Phase 3: Bayesian shrinkage of matchups (D07 alternative).
Phase 4 (owner request): **MotherDuck dashboards ("Dives")** on top of the marts, e.g. the sleeper
table with confidence bands, meta share trend by week, paper-vs-MTGO share, the matchup heatmap,
and post-ban views. Check MotherDuck's current Dives docs first: how they're created (UI, SQL or
API), whether they can be version-controlled in this repo, and sharing/privacy (the marts hold
aggregates only; keep it that way, D13/D15). Keep "Data provided by TopDeck.gg" attribution in
every dive.
Dropped: the "format epoch" cutoff idea. A ban the day before would have left zero matchup data.

## Pitfalls learned this session
- Raw deck counts let one giant week dominate shares (fixed by D19).
- The fixed 52% cutoff on a point estimate was unstable (fixed by D18).
- DuckDB `->>` binds looser than `IS NOT NULL` / `=`: always parenthesise.
- After a merge, the branch reset to origin/main shows 1 "unpushed" merge commit. Pushing it is a
  harmless fast-forward.
