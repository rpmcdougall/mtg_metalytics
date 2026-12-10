# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-10_

## State
- Pipeline live with two sources (TopDeck API + MTGODecklistCache), daily ingest 09:17 UTC,
  MotherDuck, `check` gate. PRs #1–#36; decisions D01–D29. See
  `memory/checkpoint-2026-12-01-sleeper-redesign.md` for this session's detail.
- Marts: field = paper-only (D17), event- and week-capped shares (D19); matchups pooled; ev_top6
  with 95% bands and is_sleeper needing LB > 50% (D18).
- **Modern ban 2026-11-30: Basking Broodscale + Malevolent Rumble** (owner-reported), now modelled
  (PR #16, D20): `seeds/banlist.csv`, Bloodchief dead and excluded from the post-ban field, and a
  `banned_card_pct` caveat (Amulet 73%). Matchup window 180d, field 60d.
- Merge autonomy is per session: ask at session start (see CLAUDE.md). Granted for 2026-12-03 and 2026-12-10.
- The repo is **public** (D13): never log player names or ids.
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored.

## Open threads
0. **dbt Core migration done (D24, PRs #22–#24).** Models, seeds, CLI and tests run on dbt; every
   column documented in `models/**/_*__models.yml` with data tests; CI uploads a `dbt-docs`
   artifact (`static_index.html`, fixture data); `ingest` runs `dbt test` on the warehouse after
   building. Step C's real-data tests found and fixed cache staging bugs (draws double-counted,
   League repeat runs merged, shared names); see D24 step C notes. First `ingest` run with
   `dbt test` on MotherDuck not yet seen: check its log.
   **Archetype rules review (2026-12-03, PR #25):** 8 additions from card profiles of Unknown
   decks, all `UNSURE: likely name` until the owner confirms: Boros Burn, Necrodominance, Oculus
   Ritual, 4c Omnath, Colorless Tron, Izzet Breach, Izzet Murktide, Izzet Affinity d (Emry).
   12-month Unknown 17.4% -> 11.5%. Low-share variants (Affinity a/c, Hammer a) kept and noted.
   PR #26: Blue Belcher (~670, mono-blue Lotus Bloom/Tameshi) and Red Belcher (~140, rituals;
   54 taken from Ruby Storm); Boros Ponza renamed Gruul Ponza (owner) with Sprawl/Pillage variants
   (~30 decks a year: too rare to split into the flavours the owner mentioned). Unknown 9.9%.
   PR #27: Tron-land Eldrazi builds -> Colorless Tron (owner). PR #28: D25 `name_status`
   (confirmed/likely) seed column -> `sleeper_score.name_status`; report marks likely with `?`.
   Dive `?` marker for likely names: PR #29 (2026-12-10, after daily ingests built the column).
0b. **Sideboard finder (D26, 2026-12-10, owner chose "profile + matchup lift" in a new Dive):**
   PR #30 adds `marts.sideboard_cards` (90-day play rates per archetype + `All decks`) and
   `marts.sideboard_matchup_lift` (with/without-card win rate vs an opponent; correlational,
   ~half of lift_lb>0 rows are chance). Dive "Modern Sideboard Finder" (`dives/sideboard-finder/`)
   live since PR #31 (2026-12-10); not yet seen rendering by Claude. Later: shrink lifts.
0c. **Card colours (D27, PR #32):** `seeds/card_colors.csv` from Scryfall (refresh with
   `metalytics refresh-card-colors`; needs the `mtg_metalytics` cloud environment, which allows
   api.scryfall.com + data.scryfall.io), `int_card_colors` (cast_colors strict, hybrid_colors need
   one), `marts.archetype_colors`. Dive colour filter (toggles default to the archetype's
   colours; "In your colours" field-wide cards, unplayed ones flagged as candidates): PR #33,
   merged after the 2026-12-10 manual ingest built #32. Not yet seen rendering by Claude.
   `Wear/Tear` spellings fixed via `macros/card_key.sql` (PR #34; no archetype or label changes).
0d. **Multi-source plan (2026-12-10).** Owner's Go-app prompt mapped onto this repo (ingest stays
   here; the Go app reads the marts). PR #35 = step 1: D28 finish points (`int_deck_points`),
   `meta_power` (week/month x platform: population, share, power, avg_points, baseline,
   outperform, SD tiers), `meta_tiers` (composite). Nov MTGO shares within ~1.1 pts of Quiet
   Speculation. Tiers follow QS's article (mean/SD over all named archetypes, whole-number
   cut-offs); paper scores Top 8 only, unlike QS. QS splits decks finer than us (its Esper Blink
   1.4% vs our 8.3%; Weapons Manufacturing, Goryo Blink): the comparison view should flag these.
   quietspeculation.com and tribalflamesinyourface.substack.com are allowed in the
   `mtg_metalytics` cloud environment. PR #36 = step 2 (D29): `metalytics reports` lands Karol's
   weekly breakdown (RSS, numbers only, robots.txt + conditional GET, hash skip) into raw.ext_*;
   runs in daily-ingest. `seeds/deck_alias.csv` + `marts.ext_share_comparison` (flag |gap| > 2).
   Nov: most decks within 1-2 pts of Karol; Esper Blink +5..+9 (we include Goryo Blink), Boros
   Energy -3 (unexplained yet). Only posts from late Oct 2026 have the parseable layout. Next:
   step 3 pilots / event presence / WoW change / card changes; MTGOFormatData reference
   classifier (MIT, 134 Modern archetypes, metas.json eras); rules_version stamp; QS parser.
   Dropped: mtgdecks.net scrape, Haiku pass. Gaps: cache has Challenge top 32 only, no Prelims.
1. **Owner's goal:** find lower-tier decks (rare now or faded) well positioned for meta shifts.
   The owner tracks A/B tier manually.
2. **Phases 1–4 done** (D20–D23). Phase 4: Dive "Modern Sleeper Finder" in `dives/sleeper-finder/`,
   `metalytics deploy-dives`, and the `deploy-dives` workflow on merge. Deployed 2026-12-03
   (https://app.motherduck.com/dives/f5bc2d40-0431-480b-8035-7b6ae0400842) and **the owner confirmed
   it renders well**. Cloud sessions still can't preview Dives (no MotherDuck access; esbuild via
   npx was blocked). Ideas: a TSX syntax check in CI
   (needs the owner's OK to pull esbuild from npm), and window/field filters (would need marts per
   window).
   **Findings as of 2026-12-03 (before the draw fix, which moved EV by ≤1.3 pp):** no deck earns a label. Watchlist: **Living End** (2.2%, faded from
   4.6% in Jun, EV vs top 6 52.3%, LB 49.3) and **Eldrazi Tron** (1.8%, faded from 5.5% in Apr,
   51.7%, LB 48.8). Izzet Affinity is the strongest (55%, LB 53) but B-tier at 6%. The owner
   declined a "watch" label for now (2026-12-03).
3. Archetype names: "Dimir Frog" confirmed; Colorless Eldrazi, Eldrazi Ramp, Izzet Affinity b/c,
   Azorius vs Jeskai Control, Boros vs Gruul Ponza are plausible but unconfirmed. Post-ban, the
   Eldrazi rules may need revisiting (where do former Bloodchief players go?).
4. TopDeck `eventData` keys unconfirmed (low priority).

## Next ideas (not started)
- Top-N membership uncertainty (near-ties swap members); event/pilot clustering in variance.
- mtglog integration for an online field view (MTGO top-32 shares overweight winners, D17).
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- mtglog integration and the Meta Optimizer app as mart consumers.
