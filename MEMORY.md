# MEMORY.md

Current state and next steps. Keep under 200 lines; move stale items to `memory/history.md`.
Rules live in `CLAUDE.md`, rationale in `docs/decisions.md`.

_Last updated: 2026-12-17_

## State
- Pipeline live with two sources (TopDeck API + MTGODecklistCache), daily ingest 09:17 UTC,
  MotherDuck, `check` gate. PRs #1–#38; decisions D01–D30. Latest checkpoint:
  `memory/checkpoint-2026-12-10-multisource.md`.
- Marts: field = paper-only (D17), event- and week-capped shares (D19); matchups pooled; ev_top6
  with 95% bands and is_sleeper needing LB > 50% (D18).
- **Modern ban 2026-11-30: Basking Broodscale + Malevolent Rumble** (owner-reported), now modelled
  (PR #16, D20): `seeds/banlist.csv`, Bloodchief dead and excluded from the post-ban field, and a
  `banned_card_pct` caveat (Amulet 73%). Matchup window 180d, field 60d.
- Merge autonomy is per session: ask at session start (see CLAUDE.md). Granted for 2026-12-03 and 2026-12-10.
- The repo is **public** (D13): never log player names or ids.
- Claude tooling: global instructions imported, 8 AltimateAI dbt skills vendored.

## Open threads
0. **Resume here (2026-12-10).** Feature work paused by the owner (usage). Detail of PRs #24–#36
   in `memory/checkpoint-2026-12-10-multisource.md`. **Blocker:** the first live
   `metalytics reports` run (daily-ingest 48653485771) got 403 from Substack on GitHub's runners,
   so `raw.ext_*` and `ext_share_comparison` are empty on MotherDuck. The step now only warns.
   Owner to choose: run reports elsewhere (home box / cloud session) or another source (D29).
   Everything else in that run passed (dbt test PASS=104, WARN=1 = the 146-Plains deck). Then the multi-source plan resumes at **step 3**: pilots, event presence, week-over-week change
   with a "beyond normal variation" flag, new cards per archetype. After that: MTGOFormatData
   reference classifier, `rules_version`, QS parser (see the checkpoint for the full order).
0b. **Live marts added this session:** `sideboard_cards` / `sideboard_matchup_lift` (D26, lift is
   correlational), `archetype_colors` (D27, Scryfall seed: refresh with
   `metalytics refresh-card-colors`), `meta_power` / `meta_tiers` (D28, QS-style points and
   tiers), `ext_share_comparison` (D29, Karol's weekly breakdown). Dives: Sleeper Finder (owner
   confirmed it renders) and Sideboard Finder with colour filter (not yet seen rendering).
0c. **Archetype rules:** 11 archetypes added 2026-12-03/10, then D30 (PR #38) reconciled them
   with MTGOFormatData: Goryo's Vengeance split out of Esper Blink, Jeskai Energy lists moved to
   Boros Energy, 8 ported archetypes (Neobrand, Samwise, Hollow One, Cosmogoyf Fling, Mill,
   Merfolk, Izzet Phoenix, Creativity). 180-day Unknown 9.5% -> 4.2%; the Karol comparison flags
   nothing now. New names are `likely` until the owner confirms. Remaining Unknown: generic
   Control / Wizards (needs DoesNotContain). Open: is Azorius Control really "Prison" (Erode)?
0d. **Cloud environment `mtg_metalytics`** allows api.scryfall.com, data.scryfall.io,
   quietspeculation.com and tribalflamesinyourface.substack.com (owner-approved 2026-12-10).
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

0e. **Analyses repo (2026-12-17, D31):** `rpmcdougall/metalytics_analyses`, marimo notebooks,
   read-only, aggregates only. Findings below come from a local cache-only DB (no TopDeck), so
   treat them as hypotheses until re-run on MotherDuck.
   - 01: the median matchup pair has 14 matches; detecting a 2-pt edge needs ~4,900.
   - 02: pilot skill SD ≈ +7.4 pts vs deck SD ≈ +3.5, but adjusting for pilots moves decks < 0.7 pts.
   - 03: matchups matter beyond deck strength (pair SD ≈ 0.3 logit). The D22 shrink-to-50% is
     as good as a structured model on held-out events, so no change to D22 is needed.
   - 04: no clear best response; the robust Nash mix spreads over ~6 decks; Creativity and Living
     End rate well but on thin data.
   - 06: the rules agree with decklist clusters (ARI 0.84). Unknown holds 3 candidate archetypes:
     blue Counterspell control, black sacrifice (Flare of Malice, Stitcher's Supplier, Phyrexian
     Tower), Gruul Wrenn and Six. Azorius Control and Esper Blink each cover more than one deck.
   - 06 follow-up: the 3 groups became `likely` rules (#42: Dimir Control, Golgari Graveyard,
     Gruul Valakut); Unknown 4.3% → 3.2%.
   - 05 (uses `as_of`, D32, #43): no sleeper flag fired in 14 weekly snapshots (Jul–Oct).
     Archetype ordering is weakly right (Spearman 0.20); `ev_field` calibration slope 1.38, so
     D22 shrinkage may be ~⅓ too strong for an 8-week horizon (a metric change: owner decides);
     `ev_top6` doesn't forecast share growth (0.03).
   - Open: 07 (post-ban flows) waits for late-January data. Owner will re-run 02–05 on MotherDuck.

## Next ideas (not started)
- **Source search (2026-12-10):** no new open Modern source found worth adding. TopDeck (have),
  MTGODecklistCache (have; MTGO publishes Challenge top 32 only). MTGTop8 / mtgdecks / Goldfish:
  scraping only, ToS-sensitive. Hugging Face `Bauxitiego/mtg-deck-matchup` (matchup dataset)
  is unchecked: huggingface.co isn't in the cloud environment's allowlist. Karol's feed is
  blocked on GitHub runners (D29): running `metalytics reports` elsewhere is the open option.
- Top-N membership uncertainty (near-ties swap members); event/pilot clustering in variance.
- mtglog integration for an online field view (MTGO top-32 shares overweight winners, D17).
- Bayesian shrinkage instead of the hard 0.5 cutoff (D07 alternative).
- mtglog integration and the Meta Optimizer app as mart consumers.
