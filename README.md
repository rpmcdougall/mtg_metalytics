# mtg_metalytics

Modern metagame pipeline that looks for **sleeper decks**: archetypes with a small share of the
meta that still post strong win rates against the most-played decks.

> **Data sources.** Data provided by [TopDeck.gg](https://topdeck.gg) (via its API; attribution
> required wherever this data or anything derived from it is shown). Paper events from
> [Melee.gg](https://melee.gg) and online events from [MTGO](https://www.mtgo.com/decklists), via the
> community [MTGODecklistCache](https://github.com/Jiliac/MTGODecklistCache) (Jiliac fork).
> Card colours from [Scryfall](https://scryfall.com) bulk data. Archetype rules cross-checked against
> [MTGOFormatData](https://github.com/Badaro/MTGOFormatData) (MIT). Weekly MTGO share comparison against
> [Karol Małota's MTGO Modern Breakdown](https://tribalflamesinyourface.substack.com) (numbers only).
> Personal, non-commercial use: only aggregates are published (D15).

## Quick start

```bash
uv sync                                   # Python 3.12 + deps
cp .env.example .env                      # add TOPDECK_API_KEY (MOTHERDUCK_TOKEN optional)

uv run metalytics ingest --days 60        # TopDeck API + decklist cache -> raw.*
uv run metalytics build                   # seeds + staging -> intermediate -> marts
uv run metalytics report                  # sleeper table in the terminal
```

Offline, without an API key:

```bash
uv run metalytics load-fixture tests/fixtures/topdeck_tournaments.json
uv run metalytics build --var min_matches=1 --var top_n=2
uv run metalytics report
```

Diagnostics: `uv run metalytics check` runs data-quality checks on the built tables and exits 1
on an error, for example when a guessed API field produced zero rows. `uv run metalytics inspect-raw`
prints the redacted shape of the landed payloads (key paths, types and counts, with no names or ids).

Other useful flags: `ingest --source topdeck|decklistcache` runs one source (default: both,
independently, so one failing doesn't block the other); `ingest` with no `--days` resumes from
the latest landed event (re-pulling 7 days for TopDeck, 14 for the cache); `build --select sleeper_score` rebuilds
specific models; `build --var key=value` overrides a model variable; `report --markdown` prints
a markdown table.

**Storage:** if `MOTHERDUCK_TOKEN` is set, everything goes to MotherDuck (database
`MOTHERDUCK_DATABASE`, default `metalytics`). If not, it goes to `./data/metalytics.duckdb`.

## Architecture

```mermaid
flowchart LR
    API["TopDeck.gg v2 API"] -->|ingest.py<br/>paced, retries| RAW_T[(raw.tournaments)]
    CACHE["MTGODecklistCache<br/>git repo: Melee, MTGO, ..."] -->|decklistcache.py<br/>sparse clone, Modern only| RAW_C[(raw.cache_tournaments)]
    SEED[/seeds/archetype_rules.csv/] --> SEEDS[(seeds.archetype_rules)]
    RAW_T --> STG_T["stg_topdeck__*"]
    RAW_C --> STG_C["stg_decklistcache__*"]
    STG_T --> INT_U["int_tournaments / int_standings<br/>int_decklists / int_matches<br/>(union of sources)"]
    STG_C --> INT_U
    INT_U --> INT_A[int_deck_archetypes]
    SEEDS --> INT_A
    INT_U --> INT_M[int_archetype_matches]
    INT_A --> INT_M
    INT_A --> MS[meta_share]
    INT_M --> MM[matchup_matrix]
    INT_A --> SS[sleeper_score]
    MM --> SS
    SS --> CLI["metalytics report<br/>step log + job summary"]
    INT_A --> SB[sideboard_cards]
    INT_M --> SBL[sideboard_matchup_lift]
    SCRY[/seeds/card_colors.csv<br/>from Scryfall/] --> CC[int_card_colors]
    CC --> AC[archetype_colors]
    INT_A --> PTS[int_deck_points]
    PTS --> MP[meta_power]
    MP --> MT[meta_tiers]
    INT_A --> AC
    KAROL["Karol's weekly breakdown<br/>Substack RSS"] -->|reports.py<br/>robots.txt, conditional GET| RAW_E[(raw.ext_*)]
    RAW_E --> STG_E["stg_ext__*"]
    STG_E --> EXT[ext_share_comparison]
    ALIAS[/seeds/deck_alias.csv/] --> EXT
    PTS --> EXT
```

| Layer | Schema | What it holds |
|---|---|---|
| raw | `raw` | `tournaments` (TopDeck, one row per TID) and `cache_tournaments` (one row per cache file path): untouched `payload` JSON, upserted, so re-ingesting is safe |
| seeds | `seeds` | `archetype_rules`, `banlist` and `card_colors` (Scryfall, D27) from `seeds/*.csv` |
| staging | `staging` | one set per source, same shapes: `stg_<source>__tournaments`, `__standings`, `__decklists` (one row per card per deck per board), `__matches` (one row per player per match) |
| intermediate | `intermediate` | `int_tournaments` / `int_standings` / `int_decklists` / `int_matches` (sources unioned; `source`, `site`, `platform` paper/mtgo, `event_type`), `int_deck_archetypes`, `int_archetype_matches`, `int_card_colors` (D27), `int_deck_points` (D28) |
| marts | `marts` | `meta_share`, `matchup_matrix` (sources pooled), `sleeper_score`, `meta_share_by_platform` (paper vs MTGO vs all), `meta_share_monthly` (12-month history, D21), `sideboard_cards` and `sideboard_matchup_lift` (D26), `archetype_colors` (D27), `meta_power` and `meta_tiers` (D28), `ext_share_comparison` (D29) |

**Source coverage (measured Nov 2026):** TopDeck shows about 5–11% of decklists publicly, so
only about 1% of its matches have both decks known. Melee events in the cache have essentially
every decklist and every round (98% of matches usable). MTGO Challenges publish the top-32
decks and the top-8 bracket only. MTGO Leagues publish 5-0 decks only, so they're excluded from
meta share unless `include_leagues=1`.

### dbt Core

The models are a **dbt Core** project (dbt-duckdb, D24): `dbt_project.yml`, a checked-in
`profiles.yml` (no secrets), `models/sources.yml` for the raw tables, and `seeds/*.csv`.
`models/<schema>/[<subfolder>/]<name>.sql` builds `<schema>.<name>`: the top-level folder is the
schema (`macros/generate_schema_name.sql`). Model variable defaults live in the `vars:` block of
`dbt_project.yml`.

- `uv run metalytics build [--select m] [--var k=v]` runs dbt in-process against the local file,
  or MotherDuck when `MOTHERDUCK_TOKEN` is set.
- Plain dbt also works:
  `uv run dbt build --profiles-dir . --project-dir . [--target motherduck] [--vars '{k: v}']`.
- Every model and column is documented in `models/**/_*__models.yml` (shared text in
  `models/docs.md`). Those files also hold the **data tests**: key and grain uniqueness, enums,
  ranges and share sums, with the custom generic tests in `macros/generic_tests.sql`. CI runs them
  on the fixtures, and `ingest` runs `dbt test` on the warehouse after each build. The formula
  tests stay in pytest.
- **Docs:** each CI run uploads a `dbt-docs` artifact. Download it from the run page and open
  `static_index.html` (one self-contained file, built from fixture data). Locally:
  `uv run dbt docs generate --static --profiles-dir . --project-dir .`, then open
  `target/static_index.html`. It isn't a public site (D24).

## Archetype classification

`seeds/archetype_rules.csv` has the columns
`archetype, variant, card_name, min_copies, priority, name_status, notes`.

- Each row is one requirement: the mainboard must have at least `min_copies` of `card_name`.
  Sideboards are ignored.
- Rows group into rule sets by `(archetype, variant)`. A deck matches an archetype if it meets
  **all** requirements of **any one** of its variants. Requirements never mix across variants.
  `int_deck_archetypes.archetype_variant` records which one matched.
- If a deck matches more than one archetype, the **lowest** `priority` number wins.
- A deck that matches nothing is `Unknown`. A player without a public decklist is left out.
- Card names are matched case-insensitively, using only the front face of double-faced cards.
- Rules marked `UNSURE:` in `notes` are guesses. Check them against current lists.
- `name_status` is `confirmed` or `likely` (D25), with one value per archetype. A likely name was
  inferred from card profiles and hasn't been confirmed. It surfaces as `sleeper_score.name_status`,
  and the report marks those archetypes with `?`.

## Sideboards (D26)

- **`sideboard_cards`**: one row per archetype and sideboard card, over the last 90 days
  (`sideboard_window_days`) on all platforms. Columns: `play_rate` (share of the archetype's
  decks boarding the card), `avg_copies`, and `play_rate_recent` (last 28 days) vs
  `play_rate_prior`. `All decks` rows give the field-wide view.
- **`sideboard_matchup_lift`**: for an archetype against one opponent, the mean match score
  when the card was in the sideboard vs when it wasn't (`lift`). `lift_se` is
  √(Var_with + Var_without), and the bounds are `lift ∓ confidence_z·lift_se`. Each side needs
  at least 20 matches (`sideboard_min_matches`). **This is correlation, not cause**: a card's
  lists also differ in pilot, era and the rest of the 75. Matches by one pilot aren't
  independent, and with thousands of comparisons about half the rows with `lift_lb > 0` are
  chance. Treat it as a list of candidates to test.

## Card colours (D27)

`seeds/card_colors.csv` holds every Modern legal or banned card's colours, mana cost and type
line from Scryfall. Run `uv run metalytics refresh-card-colors` after a set release and commit
the file. `int_card_colors.cast_colors` is what a card's cost strictly needs (Phyrexian and
two-brid symbols need nothing). `hybrid_colors` lists hybrid colours, of which a deck needs one.
`archetype_colors` gives each archetype the colours that at least half its decks need for a
mainboard spell (cards with a land face don't count), over the 90-day sideboard window.

## Finish points and tiers (D28)

A second, finish-based view of the meta, in the style of published metagame reports, next to the
matchup-based sleeper score. Each public deck earns points from its finish (`int_deck_points`):

| Event | Points |
|---|---|
| MTGO Challenge, Qualifier, Showcase | Top 8 = 3, Top 16 = 2, Top 32 = 1; +1 for 200+ players, +2 for 400+ |
| MTGO Preliminary | 3 / 4 / 5 wins = 1 / 2 / 3 |
| MTGO League 5-0 | 0 (1 with `include_leagues=1`) |
| Paper, Top 8 only | up to 32 players = 1, 33-128 = 2, 129-512 = 3, 512+ = 4, Pro Tour = 5 |

The cache publishes only a Challenge's top 32 (so the size bonus doesn't fire) and has no
Preliminaries, so MTGO's average is about 1.75 points per scoring result.

`meta_power` gives, per week and per month and per platform: `population` (scoring results),
`share`, `power` (sum of points), `avg_points`, `baseline` (the period's overall average) and
`outperform = avg_points - baseline`, plus SD tiers in Quiet Speculation's style: the mean and
sample SD of population (or power) over all named archetypes, rounded to whole numbers (up unless
the decimal is below .20), give `start` and `step`. Tier 3 runs from start to start + step, tier 2
for the next step, and tier 1 above that. Paper scores the Top 8 only, unlike Quiet Speculation,
because our paper sources list every deck. `meta_tiers` averages the MTGO and paper population and power
tiers into `composite_tier`, a missing tier counting as 4.

## External reports (D29)

`uv run metalytics reports` reads Karol Małota's weekly *MTGO Modern Breakdown* from its Substack RSS
feed (one request, honouring robots.txt, with a conditional GET; an unchanged post is skipped) and
stores only numbers: each deck's share of Challenge Top 32 lists, week-over-week change, event
presence, Top 8s, trophies and pilots, its "Card changes" play rates and its "On the Radar" list.
`daily-ingest` runs it before the build.

`ext_share_comparison` puts the report's share next to ours for the same ISO week (our MTGO
Challenge decks with standing 32 or better), mapped through `seeds/deck_alias.csv`, and flags gaps
over `ext_gap_flag_pts` (2 points). A flag usually means our rules group a deck differently: in
November, Karol's *Blink* is 2-4% where our Esper Blink is 7-12%, because we also count Goryo's
Blink lists. `metalytics check` lists report decks the alias seed doesn't know yet.

## The sleeper math

Windows are anchored on the **latest tournament in the data**, not on today, so rebuilding from
the same data gives the same numbers. The field uses `field_window_days` (60). Matchups use
`matchup_window_days` (180): rare decks need games, and matchups change more slowly than what
people play (D20).

**Point in time** (D32). `--var as_of=YYYY-MM-DD` rebuilds everything as if that day were the
latest: tournaments after it are dropped from every source union, and bans announced after it
don't count. Use it on a scratch database (`METALYTICS_DB_PATH`) for backtests. Archetype rules
are today's, so a deck named later is labelled with hindsight.

**Bans** (D20). `seeds/banlist.csv` lists banned cards; add a row when a ban lands. An archetype
is **dead** when every variant of its rule requires a banned card. Dead archetypes are dropped
from the field (`post_ban_field=1`, the default), so the report shows the format as it is now.
Archetypes that only *played* a banned card stay, with `banned_card_pct` as a caveat: their
pre-ban results may flatter them. `post_ban_field=0` gives the pre-ban view.

**Which field?** (D17) The field (meta share, top N, EV weights) is computed from one
`field_platform`: **`paper` by default**, or `mtgo` / `all`. Melee and TopDeck publish almost
every deck, while MTGO publishes only the top 32 of each Challenge, so MTGO shares overweight
winners (Rakdos Moonshadow: 11.0% of MTGO top-32 lists vs 4.5% of paper decks, Oct–Nov 2026).
`marts.meta_share_by_platform` shows the three side by side.

**Weighted shares** (D19). A raw 60-day deck count lets one huge event or busy week dominate:
in Oct 2026 one week held about 70% of paper decks. `int_deck_weights` caps each event at
`field_event_cap` decks (128) and each week at `field_week_cap` (300). Full weeks count equally,
and thin weeks count by their real size. `share` is the weighted share; `share_unweighted` keeps
the plain count for comparison. **Matchups are pooled** across
platforms: MTGO contributes only top-8 bracket games, about 4% of matches.
Run `metalytics build --var field_platform=mtgo` for the online view.

- **Win rate:** `(wins + 0.5·draws) / matches`, along with a Wilson 95% lower bound.
  The matchup matrix leaves out mirrors and `Unknown`.
- **Shrinkage** (D22). Every matchup is pulled toward 50% by `k` pseudo-matches (a Beta(k/2, k/2)
  prior), with `k` estimated from the data by default (empirical Bayes; about 42 on 2026 data).
  Thin matchups move a lot and well-sampled ones barely move. A pair with no games is the prior
  (50% ± its spread), not a certain 50%. `shrinkage_k=0` turns it off; then the next point applies.
- **Effective win rate `wr(a,b)`:** the observed win rate when the pair has at least
  `min_matches` matches (default 10). Otherwise it's 0.5. Mirrors and `Unknown` are always 0.5.
- **`ev_field`** = Σ_b share_b · wr(a,b). `Unknown` counts as part of the field.
- **`ev_top6`**: the same sum over only the `top_n` (default 6) most-played archetypes,
  renormalised so their shares add up to 1.
- **`projected_share`**: 3 rounds (`replicator_rounds`) of replicator dynamics:
  share′(a) ∝ share(a) · EV(a), with EV recomputed against the shifted field each round.
- **`coverage` / `coverage_top6`**: how much of the opposing field (mirror excluded) is backed
  by real matchup data instead of the 0.5 fallback.
- **`ev_top6_se` / `ev_top6_lb` / `ev_top6_ub`** (D18): a confidence band on `ev_top6`.
  SE = √Σ w_b²·Var(p̂_ab), with w_b the opponent's renormalised top-N share and
  Var(p̂) = ((W + D/4)/n − p̂²)/n per matchup (match scores 1 / ½ / 0). Mirrors and
  fallback pairs add no variance, since they're assumptions (see coverage). The bounds are
  `ev_top6 ∓ confidence_z·SE` (default 1.96, about 95%). Shares are treated as fixed.
- **`ev_proj_top6`** (+ `_lb`): the same EV against the top N of the *projected* meta.
- **`sleeper_label`** (D21). The target is lower-tier decks; the A/B tiers are tracked by hand.
  A deck is *positioned* if it's outside the top N, has `coverage_top6 ≥ 0.5`, and, against the
  current **or** projected top N, has EV ≥ 52% with a lower bound > 50%. Then the first match wins:
  - **faded & positioned**: peak reliable monthly share ≥ 5% in the last 12 months
    (`meta_share_monthly`), < 2% now
  - **rising**: share < 5%, recent share (last 28 days) ≥ 1.5× the prior share
  - **rare & strong**: share < 3%

  `is_sleeper` = has a label. Every threshold is a var (`rare_max_share`, `faded_peak_min`,
  `faded_now_max`, `rising_max_share`, `rising_min_growth`, `rising_recent_days`). The report shows `EV top-N (95% CI)` and ranks
  by the lower bound.

## Dashboards (MotherDuck Dives)

`dives/<name>/` holds MotherDuck Dives as code: a React component (`<name>.tsx`) plus
`dive_metadata.json`, following MotherDuck's blessed-dives-example layout (D23).
`uv run metalytics deploy-dives` creates each Dive, or updates it by exact title. It needs
`MOTHERDUCK_TOKEN`; `--dry-run` prints the SQL offline. The `deploy-dives` workflow runs it on
merges that touch `dives/`. Dives are private to the token owner.

**Modern Sleeper Finder** (`dives/sleeper-finder/`):
- **Sleeper table:** share, peak, EV vs the top decks with its 95% CI, EV vs the projected
  meta, the label, and ban caveats.
- **Selected archetype:** its monthly share trend (paper vs MTGO) and its matchups (raw and
  shrunk win rates).
- **Platform comparison:** paper vs MTGO share.
- **Live filters:** the label thresholds are sliders. The Dive recomputes labels from
  `sleeper_score` columns, and tests check that its defaults equal the pipeline's. The windows
  and the paper/MTGO field are pipeline settings (`build --var`).

**Modern Sideboard Finder** (`dives/sideboard-finder/`), built on the sideboard marts (D26):
- **What an archetype boards:** pick an archetype to see its sideboard cards over 90 days, with
  play rate, average copies and the recent-vs-prior trend.
- **Matchup lift:** pick an opponent to see the cards whose presence goes with a higher win rate
  in that matchup, with a 95% CI. This is correlation, not cause, and the Dive says so.
- **Rising field-wide:** the sideboard cards gaining the most play across all decks.

## Scheduled ingest

`.github/workflows/ingest.yml` runs every day at 09:17 UTC, and you can also start it by hand
with an optional `days` backfill. It uses the repository secrets `TOPDECK_API_KEY` and
`MOTHERDUCK_TOKEN`. Each source ingests in its own step, so one failing doesn't block the
other, but the run still ends red. After building, each run prints the redacted payload shape and the sleeper
table to the step log (readable in the GitHub mobile app; the table also goes to the job summary),
then runs `metalytics check`, which fails the run if parsing broke. Without a MotherDuck token, it
pulls a full 60-day window each time, and uploads the DuckDB file as an artifact only on a
private repo. `ci.yml` runs ruff and pytest on every PR.

## Development

```bash
uv run pytest            # runs fully offline against tests/fixtures/
uv run ruff check . && uv run ruff format .
```

## Known gaps / TODO

- The decklist cache is a volunteer scraper. The original (Badaro's) stopped in 2025. The check
  `decklistcache: days since newest event` warns when it goes stale.
- The same paper event could in theory appear on both TopDeck and Melee. That hasn't been seen,
  and there's no dedupe yet.
- `eventData` keys from TopDeck are unconfirmed (`TODO(api)` in staging).
- Planned: a Meta Optimizer app and joining personal MTGO logs (mtglog).

---
Data provided by [TopDeck.gg](https://topdeck.gg). Melee.gg and MTGO data via
[MTGODecklistCache](https://github.com/Jiliac/MTGODecklistCache).
