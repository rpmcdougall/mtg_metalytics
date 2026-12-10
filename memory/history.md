# Memory history

Archived MEMORY.md items, newest first.

_(empty)_

## Open threads as of 2026-12-10 (moved from MEMORY.md)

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
