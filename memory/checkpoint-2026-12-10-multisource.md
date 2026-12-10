# Checkpoint 2026-12-10: sideboard finder, card colours, finish points, external reports

One long cloud session (2026-12-03 to 2026-12-10, PRs #24–#36). Merge-on-green was granted
for the session. Rationale lives in `docs/decisions.md` (D24–D29); this file is the narrative.

## What shipped
| PR | What | Decision |
|---|---|---|
| #24 | dbt docs + data tests; cache staging fixes (draws double-counted, League repeat runs, shared names) | D24 step C |
| #25–#27 | 11 new archetypes from Unknown profiles (Boros Burn, Necrodominance, Oculus Ritual, 4c Omnath, Colorless Tron, Izzet Breach, Izzet Murktide, Affinity Emry, Blue/Red Belcher, Gruul Ponza); Tron-land Eldrazi -> Colorless Tron. Unknown 17.4% -> 9.9% (12 months) | rules seed |
| #28–#29 | `name_status` (confirmed / likely) in the seed and `sleeper_score`; `?` in report and Dive | D25 |
| #30–#31 | `sideboard_cards`, `sideboard_matchup_lift`; Sideboard Finder Dive | D26 |
| #32–#34 | Scryfall colour seed, `int_card_colors`, `archetype_colors`; Dive colour filter; `card_key` macro (`Wear/Tear`) | D27 |
| #35 | `int_deck_points`, `meta_power`, `meta_tiers` (Quiet Speculation-style points and SD tiers) | D28 |
| #36 | `metalytics reports` (Karol's weekly breakdown), `deck_alias` seed, `ext_share_comparison` | D29 |

## Multi-source plan (owner's Go "metaopt" prompt, adapted)
The owner pasted a prompt written for a Go app. Decision: **ingest and marts stay in this repo**;
the Go app reads the MotherDuck marts. Build order as agreed:
1. Finish points, power, SD tiers (done, #35). Validated against QS November 2026 MTGO shares:
   all within ~1.1 pts (Bloodchief 11.0 vs 10.8, Moonshadow 10.2 vs 9.1, Energy 7.1 vs 6.9,
   Azorius Control 7.5 vs UW Control 6.6, Amulet 6.3 vs 6.1, Prowess 6.3 vs 5.3, Storm 4.2 vs
   4.1). Our MTGO baseline 1.76 vs QS 1.56 (no Prelims, Challenge top 32 only).
2. External reports (done, #36). Karol's feed: only posts from late Oct 2026 on have the
   parseable stats lines. Nov comparison: most decks within 1-2 pts; flagged Esper Blink +5..+9
   (we include Goryo Blink) and Boros Energy -3 (not explained yet).
3. **Next:** pilots (distinct pilots, top pilot's share), event presence, week-over-week change
   with a "beyond normal variation" flag (vs rolling SD of the deck's last 8 weeks), cards new to
   an archetype this week.
4. MTGOFormatData (Badaro, MIT; Jiliac maintains Modern; 134 archetypes, `metas.json` eras) as a
   reference classifier plus a disagreement report; then the owner decides whether to adopt it.
5. `rules_version` stamp on archetype assignments.
6. Quiet Speculation monthly parser (HTML tables) into the same `raw.ext_*` tables.
Dropped: mtgdecks.net scrape (their numbers are their analysis; paper overlaps ours), the Haiku
pass, and systemd scheduling (GitHub Actions runs everything).

## Things learned
- QS tier method: mean and SD over **all** decks (outliers removed, unspecified), rounded up
  unless the decimal is below .20; QS scores every reported paper deck, we score paper Top 8 only.
- QS splits decks finer than our rules (~120 deck types vs our ~32 archetypes), so our tiers are
  stricter and some of our archetypes are several of theirs.
- Badaro/MTGODecklistCache shut down in June 2025; Jiliac's fork is the live one. Neither has a
  LICENSE file, which matches D15 (personal use, aggregates only).
- Scryfall names with a double quote break dbt-duckdb's seed loader: stripped in `scryfall.py`.
- Hybrid mana must not count as both colours (made Blue Belcher look WUB): `hybrid_colors` split
  out; land-face MDFCs ignored for archetype colours.
- Karol uses curly apostrophes and a Unicode minus; staging straightens them for `card_key`.

## Unverified at the end of the session
- The Sideboard Finder Dive and its colour filter have not been seen rendering by Claude
  (cloud sessions can't reach MotherDuck).
- First live `metalytics reports` run (daily-ingest 48653485771, 2026-12-10): **403 Forbidden**
  from Substack on GitHub's runner (robots.txt was fetched and allowed it). Ingest, build, checks
  and `dbt test` (PASS=104, WARN=1) all passed; `ext_share_comparison` built with 0 rows. The
  workflow step now warns instead of failing the run. Needs the owner's call (see D29).
- Archetype names marked `likely` still need the owner's confirmation.
