# Decision log

Lightweight ADRs, newest last. Each entry: what was decided, why, and what it costs.
Status: **accepted** (in force), **provisional** (a guess to revisit once real data lands),
**superseded by Dnn**.
Changing a metric definition or a layer boundary needs a new entry here before the code change.

---

### D01: DuckDB locally, MotherDuck in prod, one code path
**Status:** accepted · 2026-12-01
Same SQL runs in both. `db.connect()` picks MotherDuck when `MOTHERDUCK_TOKEN` is set,
otherwise `./data/metalytics.duckdb`.
*Cost:* the DuckDB version is tied to what MotherDuck supports (see D10).

### D02: dbt-shaped regex runner instead of dbt (for now)
**Status:** accepted · 2026-12-01
`runner.py` supports `ref` / `source` / `var` and CSV seeds, works out dependency order from
`ref` calls, and builds every model as a table. Models use only dbt syntax, so moving to
dbt-duckdb means adding `dbt_project.yml` and `sources.yml`, not rewriting SQL.
*Cost:* no Jinja macros, no incremental models, no schema.yml tests. Move to real dbt when one
of those is actually needed.

### D03: Raw keeps the full API JSON; field names exist only in staging
**Status:** accepted · 2026-12-01
`raw.tournaments` stores each TopDeck tournament object untouched, upserted on tournament ID.
Every API field name is referenced only in `models/staging/` (plus `ingest.tournament_id` and
`ingest.tournament_start`).
*Why:* the API schema was unverified when this was built (D04), so a fix touches one layer and a
rebuild replays history without re-fetching.

### D04: TopDeck v2 response shape is a guess
**Status:** mostly confirmed · 2026-12-01 (first real run, `inspect-raw`)
The OpenAPI spec couldn't be reached from the build session, so field names came from memory.
Confirmed: `TID`, `startDate`, `swissNum`, `topCut`, `tournamentName`,
`rounds[].tables[].{players[].{id,name}, winner, winner_id, status}` with `"Draw"` as the draw
marker, `standings[].{wins,losses,draws,decklist,deckObj}` with
`deckObj.{Mainboard,Sideboard}.{card}.{count,id}` plus `deckObj.metadata`.
Extra fields seen: `tables[].winner_games/loser_games`.
**Wrong:** standings carry **no `name`/`id` by default**, so `player_key` was NULL and nothing
joined. Ingest now requests `columns: [name, id, decklist, wins, draws, losses]`; confirmed
working 2026-12-01 (`standings[].id` / `.name` present). Still unconfirmed: `eventData` keys.
Rate limit: bursts of about 6 requests get 429; ingest paces requests 12s apart.

### D05: Archetype classification uses all-of rules, mainboard only, lowest priority wins
**Status:** accepted · 2026-12-01
Every requirement listed for an archetype must hold (≥ `min_copies` in the mainboard). Ties go to
the lowest `priority` number. No match means `Unknown`. Players with no public list are
excluded, which is different from being `Unknown`.
*Cost:* there's no "any-of" yet. A variant that needs alternative cards has to be its own
archetype row set. Many rules are guesses (marked `UNSURE:` in the seed).

### D06: Win rate counts draws as half a win
**Status:** accepted · 2026-12-01
`win_rate = (W + 0.5·D) / matches`, with a Wilson 95% lower bound clamped at 0. This keeps the
matrix symmetric: wr(A,B) + wr(B,A) = 1.
*Cost:* intentional draws in the last rounds of a tournament are counted as half-wins.

### D07: Thin samples, mirrors and Unknown count as 0.5
**Status:** accepted · 2026-12-01
When estimating EV, any matchup with fewer than `min_matches` (default 10) is treated as 0.5,
as are mirrors and anything involving `Unknown`. `coverage` shows how much of the field was
real data rather than 0.5.
*Why:* thin data pulls EV toward 0.5 instead of producing big swings.
*Alternative considered:* Bayesian shrinkage (beta prior). Better, but harder to explain. A good
next step once there's real data.

### D08: Windows are anchored on the latest tournament in the data, not on now()
**Status:** accepted · 2026-12-01
`window_days` (default 60) counts back from `max(start_at)`, so rebuilding from the same raw
data gives the same numbers.

### D09: Field share includes Unknown; projection uses replicator dynamics
**Status:** accepted · 2026-12-01
Shares are a fraction of all public decks, `Unknown` included. `projected_share` runs
`replicator_rounds` (default 3) rounds of share′ ∝ share · EV, recalculating EV against the
shifted field each round. `Unknown` plays 0.5 against everything.
*Caveat:* this is a toy model of how the meta adapts. It ignores new decks, banlists and
switching costs.

### D10: DuckDB pinned to 1.5.6
**Status:** accepted · 2026-12-01
MotherDuck's extension refused to load on DuckDB 2.0.1. Bump only after checking MotherDuck's
supported versions. 1.5 binds `->>` looser than `=`, so JSON arrows next to comparisons need
parentheses.

### D11: Vendored skills stay unmodified; adaptations live in CLAUDE.md
**Status:** accepted · 2026-12-01
The AltimateAI dbt skills are copied as-is into `.claude/skills/` (see its README), so updating
them from upstream is a plain copy. The translation from dbt commands to this repo's runner is in
`CLAUDE.md`. `altimate-code` was left out on purpose.

### D12: Global instructions are committed and imported
**Status:** accepted · 2026-12-01
Cloud and mobile sessions can't read `~/.claude/CLAUDE.md`, so a copy lives at
`docs/claude/global-instructions.md` and `CLAUDE.md` imports it. Project rules win on conflict.

### D13: Public repo, so diagnostics are redacted and post-build checks gate the run
**Status:** accepted · 2026-12-01
The repo and its Actions logs are public. API field names are verified via `metalytics inspect-raw`,
which prints paths, types and counts. It shows no string values except safe enums, collapses
card- and player-keyed maps to `{*}`, and prints rare or non-identifier keys as `{rare}`.
`metalytics check` runs last in `daily-ingest` and fails the run on ERROR checks, so a broken field
guess can't pass as "success".
*Cost:* the redaction is a heuristic. A new payload field holding personal data inside a fixed key
(e.g. `$.organizer`) shows only its type, which is fine, but a novel structure could slip past.
Review the shape output before adding new safe keys.
*Alternative:* make the repo private. That would remove the leak risk but also the free public
Actions minutes.

### D14: Public-decklist coverage is the binding constraint
**Status:** resolved by D15 · 2026-12-01
The first real run had about 5–11% of standings with a public decklist. A match counts in the
matrix only if both decks are public, so roughly 1% of matches are usable. Expect almost every
matchup to stay under `min_matches` and fall back to 0.5 (D07). Options to decide between:
(a) longer backfill (cheap, linear gain); (b) a second source with public Modern lists
(MTGO league/challenge dumps, other aggregators), checking terms of use first;
(c) archetype-only coverage: use whatever TopDeck exposes about a player's deck without the full
list, if anything; (d) accept that matchups come from (b) and TopDeck only provides meta share.

### D15: Add MTGODecklistCache (Jiliac fork) as a second source; pool paper and MTGO
**Status:** accepted (owner, 2026-12-01). The League exclusion was approved by the owner at merge (PR #8).
TopDeck alone gives about 1% of matches with both decks known (D14). The community cache, a
daily scrape of Melee.gg, MTGO and others as JSON in a public git repo, had 65 Modern Melee events,
6,637 players and 18,178 matches in Oct–Nov 2026, with **98% of matches having both decks**.
MTGO files carry top-32 decks and the top-8 bracket only. Leagues carry 5-0 decks only.
- **Owner's call:** take all of it, for personal use only. Publish aggregates only, and credit
  TopDeck, Melee.gg and MTGO.
- **Fork choice:** Jiliac/MTGODecklistCache (last commit 2026-11-30; the original Badaro repo
  shut down 2025-06). fbettega/MTG_decklistcache is a near-identical alternative.
- **Ingest:** depth-1, blobless, sparse clone of only the month folders in the window. Modern
  files only; `topdeck.gg` folder skipped (ingested directly).
- **Pooling:** paper and MTGO results are combined in all marts. `platform`/`event_type` are kept
  in intermediate so they can be split later.
- **Leagues:** excluded from meta share and the sleeper field (`include_leagues=0`), because
  publishing only 5-0 decks would inflate winners. They contribute no matchups either way.
*Risks:* volunteer scraper (freshness check warns at more than 7 days stale); no license on the
fork; possible duplicate events across TopDeck and Melee (not seen, no dedupe yet).
*Supersedes:* the open question in D14.

### D16: Archetype rules get variants and are tuned on real decklists
**Status:** accepted · 2026-12-01 (names marked UNSURE await the owner)
"All cards must match" couldn't express decks with two common builds (Prowess with or without
Slickshot, for example). The seed now has a `variant` column: an archetype matches if any one
variant fully matches.
Rules were re-derived from about 10.5k public Oct–Nov 2026 decks in the cache. That took
`Unknown` from 49% to 14%. The biggest single fix was Eldrazi Bloodchief Combo, which is
Basking Broodscale + Blade of the Bloodchief, about 14% of the field. The old rule had been
catching a different Eldrazi deck.
*Alternative considered:* unsupervised clustering of decklists. That's more automatic but
produces labels nobody recognises. Hand rules stay explainable and are reviewed by the owner.

### D17: The field is paper-only by default; matchups stay pooled
**Status:** accepted (owner, 2026-12-01)
MTGO publishes only the top 32 of each Challenge (plus top-8 brackets), while Melee and TopDeck
publish nearly every deck. Pooled shares therefore mixed a winners-only sample with full fields.
Measured on Oct–Nov 2026: Rakdos Moonshadow was 11.0% of MTGO top-32 lists but 4.5% of paper
decks; Esper Blink 7.2% vs 11.2%. That changed the top 6.
- **Field** (meta_share, sleeper shares, top N, EV weights) = `field_platform`, default `paper`;
  `mtgo` or `all` on request. `sleeper_score.field_platform` records which one was used.
- **Matchups** stay pooled. MTGO is about 4% of classified matches (top-8 only), and dropping it
  moves EVs by at most about a point.
- **Visibility:** `marts.meta_share_by_platform` keeps the platform comparison queryable.
*Effect (Oct–Nov 2026):* sleepers went from Amulet Titan alone (pooled) to Amulet Titan, Rakdos
Moonshadow and Living End (paper field).
*Caveat:* the paper field is the field at events that publish lists (Melee/TopDeck), not every
local store. For an online field, the owner's own mtglog data beats MTGO top-32 lists.

### D18: Confidence bands on ev_top6; a sleeper's lower bound must clear 50%
**Status:** accepted (owner, 2026-12-01)
A fixed 52% cutoff on a noisy point estimate flipped Living End in and out of the sleeper list
between runs. `sleeper_score` now carries `ev_top6_se`, `ev_top6_lb` and `ev_top6_ub`
(normal approximation, `confidence_z`, default 1.96), and `is_sleeper` also requires
`ev_top6_lb > 0.50`.
- **Variance model:** Var(Σ w_b p̂_b) = Σ w_b² Var(p̂_b). Matchups are independent samples, shares
  are fixed (thousands of decks), and Var(p̂) = ((W + D/4)/n − p̂²)/n accounts for draws.
- **Fallback pairs** (< min_matches, assumed 0.5) add zero variance. That understates uncertainty
  when coverage is low, so read the band together with `coverage_top6`.
- **Not modelled:** uncertainty in which decks are in the top N (near-ties can still swap
  members), and pilot or event effects (paper matches cluster by event).
*Effect (Oct–Nov 2026, paper field):* sleepers are Rakdos Moonshadow (55.0%, 52.1–58.0) and Amulet
Titan (55.3%, 51.8–58.8). Living End (52.5%, 47.7–57.3) no longer qualifies.
*Alternative considered:* Bayesian shrinkage of matchups (D07). Complementary, and still open.

### D19: Field shares cap each event's and each week's weight
**Status:** accepted (owner, 2026-12-01)
The owner noticed Rakdos Moonshadow was being called a "sleeper" despite being popular. Cause: a
raw 60-day deck count. The Oct 5 2026 week held 4,806 of about 7,000 paper decks (one event alone
had 1,228), and Moonshadow was about 3% that week against 6–17% in later weeks.
- `int_deck_weights`: deck weight = least(1, field_event_cap / event size), then scaled so each
  week totals at most field_week_cap. Defaults are 128 (about the paper p90 event size, which
  trims only the giants) and 300 (a normal full week).
- Shares and top-N use weighted decks. `share_unweighted` and raw `decks` are kept.
- Matchups stay deck-weighted: more matches is simply more evidence.
*Effect (Oct–Nov paper field):* Moonshadow 4.5% → 6.5%, now top 6 (popular and winning, 54.0%).
Bloodchief 14.7% → 11.1%. Amulet Titan's lower bound drops to 49.8% (just short). Izzet Affinity
(5.4%, #8) becomes the only sleeper.
*Open:* (1) "not in the top N" makes #7–#8 decks eligible as "sleepers"; a share ceiling may fit
the intent ("low meta share") better. (2) Older in-window weeks still count fully; a recency
decay would track the current meta more closely.

### D20: Post-ban field, dead vs affected archetypes, separate matchup and field windows
**Status:** accepted (owner, 2026-12-02). This is Phase 1 of the sleeper redesign.
The owner's goal is lower-tier decks (rare now, or faded) that are well positioned as the meta
shifts. Basking Broodscale and Malevolent Rumble were banned on 2026-11-30 (owner-reported),
which killed the most-played deck.
- **`seeds/banlist.csv`** lists banned cards. `int_archetype_status.is_dead` is true when every
  rule variant of an archetype requires a banned card (Eldrazi Bloodchief Combo); one legal
  variant keeps it alive.
- **Post-ban field** (`post_ban_field=1`, the default): dead archetypes leave the field, their share
  is spread over the rest, and matchups against them are never used.
- **Affected archetypes** keep their pre-ban data with a `banned_card_pct` caveat (Amulet Titan 73%,
  Golgari Yawgmoth 98%, Eldrazi Ramp 49%).
- **Windows:** `matchup_window_days` = 180 (rare decks need games; matchups change slowly);
  `field_window_days` = 60 (what people play now).
*Rejected:* a "format epoch" date that drops all matchups before the latest ban. The day after a
ban that would leave no data at all.
*Effect (Oct–Nov data):* sleepers are Izzet Affinity (6.1%) and Amulet Titan (3.7%, with the ban
caveat). Living End (2.1%) and Eldrazi Tron (1.8%) are close but still uncertain.
*Next:* Phase 2 (labels: rare & strong, faded & positioned, rising; under 3% share for "rare";
12-month backfill), Phase 3 (shrinkage), Phase 4 (MotherDuck Dives).

### D21: Sleeper labels: rare & strong, faded & positioned, rising (Phase 2)
**Status:** accepted (owner, 2026-12-03); built (PRs #17, #18)
The owner's target is lower-tier decks: rare now, or faded from popularity, and well positioned
as the meta shifts. A and B tiers they track by hand.
- **2a, history:** weights cover `history_window_days` (365) with `in_field_window` for the
  current 60 days. `marts.meta_share_monthly` gives weighted monthly shares; `is_reliable` needs
  `min_month_decks` (100). A check warns if a reliable month is over 50% Unknown, since the rules
  are tuned on recent lists.
- **2b, labels** (approved thresholds, all tunable vars):
  - rare & strong: share < 3%, positioned
  - faded & positioned: peak reliable monthly share ≥ 5% in the last 12 months, share < 2% now,
    positioned
  - rising: share < 5%, recent share at least 1.5× the prior share, positioned
  - "positioned" = lower bound vs the current or projected top N > 50% (D18 band)
- `is_sleeper` now means "has a label". "Rising" never fires when the field has no prior-period
  data, so every deck doesn't look "new".
*Later:* the owner wants these thresholds and windows as dashboard filters (Phase 4, Dives).

### D22: Empirical-Bayes shrinkage of matchups (Phase 3)
**Status:** accepted (owner, 2026-12-03)
Rare decks have thin matchups. The hard "under 10 matches → 50% with zero variance" rule
(D07/D18) was both noisy above the cutoff and overconfident below it.
- `matchup_matrix.win_rate_shrunk` = posterior mean of a Beta(k/2, k/2) prior plus W/L/D (draws
  count as half), with the posterior variance in `win_rate_shrunk_var`.
- `k` by method of moments around 0.5: observed spread minus sampling noise over pairs with 10+
  matches, so the true spread τ² gives k = 0.25/τ² − 1, clamped to 2–500, fallback 40. On the
  2026 data k ≈ 42, so true matchups vary by about ±7.6 points.
- `sleeper_score` uses shrunk rates for every pair. A pair with no games is the prior, 50% with
  variance 1/(4(k+1)). Mirrors and Unknown stay exactly 0.5. `shrinkage_k=0` reproduces D18.
*Effect:* well-sampled decks barely change. No-data rows lose their fake certainty (Boros Ponza's
lower bound went from 50.0 to 43.0). Living End (LB 49.3) and Eldrazi Tron (48.8) stay promising
but unproven: the limit is the number of games, not the method.
*Pitfall found:* DuckDB `greatest()` ignores NULLs, so an empty aggregate silently became k = 500.
Guard with count(*).

### D23: MotherDuck Dives as code, with label thresholds as live filters (Phase 4)
**Status:** accepted (owner, 2026-12-03); first Dive deployed, and the owner confirmed it renders
- Layout follows MotherDuck's `blessed-dives-example`: `dives/<name>/<name>.tsx` plus
  `dive_metadata.json`. `metalytics deploy-dives` is a Python port of its deploy script:
  `MD_LIST_DIVES` to match by exact title, then `MD_CREATE_DIVE` or
  `MD_UPDATE_DIVE_CONTENT` + `MD_UPDATE_DIVE_METADATA`. The content is read with
  `read_text()` and never spliced into SQL. Duplicate titles are refused.
- The Dive reads the private `md:metalytics` database and is **not shared** (D13/D15).
- **Filters:** the label thresholds are recomputed in the Dive's SQL from `sleeper_score`
  columns, so they need no pipeline run. Defaults must equal `DEFAULT_VARS`, and at defaults the
  Dive's labels must equal `sleeper_label`; both are tested. Windows and the field platform stay
  build-time vars. Making them filters would mean precomputing marts per window.
- **Verification limits:** cloud sessions can't reach motherduck.com, so there's no
  `get_dive_guide` and no live preview. The sandbox also blocked running esbuild through npx. The
  safeguards are that every Dive query runs in tests against the fixture warehouse, interpolation
  is limited to `num()`/`q()`, and CI dry-runs the deploy. The first real deploy and render are
  checked from the workflow log and by the owner opening the Dive.

### D24: Move the models to dbt Core; docs as a CI artifact
**Status:** accepted (owner, 2026-12-03); done (PRs #22, #23, #24). Supersedes D02.
- **dbt-duckdb** (dbt-core 1.12.8, dbt-duckdb 1.11.1) runs alongside the DuckDB 1.5.6 pin (D10).
  The project file, a checked-in `profiles.yml` (targets `local` and `motherduck`, no secrets),
  `models/sources.yml`, seed column types, and a `generate_schema_name` macro keep the relation
  names (`staging.*`, `intermediate.*`, `marts.*`, `seeds.*`) that the CLI, checks, report and
  Dives use.
- **Parity verified before switching:** dbt and the runner built identical relations: 23 of 23 on
  the fixtures (apart from ~1e-16 float noise from threaded summation in the replicator) and 23 of
  23 on 12 months of real data (34k decks) at 9 decimal places.
- **Owner's choices:** a *full* move. The pytest suite moves to dbt invocations and the regex
  runner is deleted (step B), accepting slower tests. Docs (`dbt docs generate`) ship as a
  **CI artifact, not a public site**, because GitHub Pages can't do real auth and everything on
  it would mirror the public repo anyway. Cloudflare Pages + Access with a private repo is the
  path if a protected site is wanted later.
- Steps: **A** project + CI `dbt build` on fixtures; **B** tests, CLI and workflows on dbt, with
  the runner removed and the var defaults owned by `dbt_project.yml`; **C** `schema.yml` docs,
  dbt tests, and the docs artifact.

*Step B notes:* `mtg_metalytics.build` runs dbt in-process. It parses once and reuses the manifest,
so each later run takes ~0.3 s; runtime `--vars` are honoured, and dbt-duckdb shares the caller's
open DuckDB file. The tests' `con` fixture is now a temp **file** and `dbt_run()` replaces
`runner.run()`. All 134 tests pass unchanged in substance. The suite takes ~2.5 min serially and
~45 s with pytest-xdist (`-n auto`). `DEFAULT_VARS` is read from `dbt_project.yml`, with the
values verified identical. The regex runner is deleted.

*Step C notes:* every model and column is documented in YAML, and the YAML carries the data tests;
custom generic tests replace dbt-utils. CI uploads `dbt docs generate --static` from the fixture
DB as the `dbt-docs` artifact, and `ingest` runs `dbt test` on the warehouse; it prints failing
counts, never rows. On 12 months of real data, the grain tests found three decklist-cache bugs,
fixed in staging. These are bug fixes, not metric changes:
1. Melee lists most **drawn** pairings twice (once per player), plus a few as `0-2-0` + `0-0-0`.
   Draws were double-counted: paper draw share fell from 5.9% to 3.0%. Staging now keeps one
   listing per pairing per round and drops `0-0-0` (unreported) tables, as TopDeck staging does.
2. An MTGO League with the same player 5-0 twice merged the two decks; repeat runs are now
   `name #2`, ... (389 decks a year).
3. One display name used by two people in an event (3 a year) can't be attributed and is dropped.
Impact: EV moved by at most 1.3 pp and one matchup by 6.5 pp; no sleeper label changed. A
`copies > 99` test stays a warning (a real deck lists 146 Plains).

### D25: Archetype name confidence as a mart column
**Status:** accepted (owner, 2026-12-03).
- Archetype names inferred from card profiles (eleven added on 2026-12-03) are educated guesses
  until the owner confirms them. The owner wanted that visible, not buried in seed `notes`.
- **Seed:** `archetype_rules.name_status` is `confirmed` or `likely`, with one value per
  archetype (pytest enforces this). `int_archetype_status.name_status` is `likely` if any of
  the archetype's rows is.
- **Mart contract:** `sleeper_score.name_status` is a new column, appended last (no existing column
  moves). It is NULL for Unknown.
- **UI:** the report marks likely names with `?` and a legend. The Dive follows in a separate PR,
  after the next ingest has rebuilt `sleeper_score` in MotherDuck, because the Dive deploys on
  merge and would otherwise query a column that isn't there yet.
- **Ops:** seeds now load with `+full_refresh: true`. A seed that gains a column otherwise fails
  against the existing table, locally and in MotherDuck. Seeds are tiny, so recreating them
  every run costs nothing.
- Confirming a name means flipping its rows to `confirmed` and dropping `UNSURE:` from its notes.

### D26: Sideboard marts: play rates and with/without matchup lift
**Status:** accepted (owner, 2026-12-10). The owner wanted sideboard answer candidates, chosen by
selecting an archetype; scope "profile + matchup lift", shown in a new Dive.
- **Play rates** (`sideboard_cards`): unweighted share of an archetype's public decks that board
  a card. The window is 90 days (sideboards move faster than matchups) and covers all platforms,
  MTGO Leagues included: where you play doesn't change what you board. No event or week caps:
  this describes what lists contain, not who is in the field.
- **Lift** (`sideboard_matchup_lift`): within one archetype against one opponent, the mean match
  score with the card in the sideboard minus without it. It uses the matchup window (180 days)
  because it needs games. The SE uses the D18 per-match variance. It's **correlational**: no
  per-game sideboarding data exists, and pilot, era and the rest of the 75 confound it. On 12
  months of real data, 5.3% of 3,698 rows have `lift_lb > 0`, against ~2.5% expected by chance,
  so there's signal, but roughly half the positives are noise. Shrinking lifts or correcting for
  multiple comparisons are possible follow-ups.
- **Colours are out of scope:** the cache has no card colour data. Filtering "cards in my colours
  across archetypes" needs a Scryfall-derived seed, which would be a new source.
- New mart tables only; no existing column changes.


### D27: Card colours from a Scryfall seed; archetype colours
**Status:** accepted (owner asked for it, 2026-12-10). Lets the Sideboard Finder filter cards to
a deck's colours, which D26 left out.
- **Source:** Scryfall's Oracle Cards bulk file, filtered to Modern legal or banned cards
  (~23k), committed as `seeds/card_colors.csv`. It's a seed, not an ingested source: card
  colours change only when a set is released, the file is small, and builds and tests stay
  offline. `metalytics refresh-card-colors` rewrites it. It needs api.scryfall.com and
  data.scryfall.io, which the `mtg_metalytics` cloud environment allows. A `check` warning fires
  when fewer than 99% of decklist cards have a colour (99.94% on 12 months of real data; the
  misses are cards Scryfall doesn't list). Some sources spell split cards `Wear/Tear`; the
  `card_key` macro (`macros/card_key.sql`) maps both spellings to the front face, except for real
  names with a slash (`Summon: Choco/Mog`, `SP//dr, Piloted by Peni`), which a test keeps listed.
- **Python stores Scryfall's fields as they are** (colours, cost, type line); SQL
  (`int_card_colors`) decides what a cost needs. Phyrexian and two-brid symbols need nothing.
  Hybrid symbols go to a separate `hybrid_colors`, of which a deck needs one. Counting them as
  both colours made Blue Belcher WUB (Suppression Ray {W/U}) and Ruby Storm RG (Manamorphose).
- **Archetype colours** (`archetype_colors`): a colour counts when at least half the archetype's
  decks (`archetype_color_min_share`) have a mainboard spell that strictly needs it, over the
  90-day sideboard window. Cards with a land face are ignored, since off-colour decks play MDFCs
  like Witch Enchanter as lands. Checked by eye on real data: Esper Blink WUB, Boros Energy WR,
  Blue Belcher U, Ruby Storm R, Eldrazi Tron colourless.
- New seed and new tables only; no existing column changes. The Dive uses them in a follow-up
  PR after an ingest has built them (D25 deploy order).

### D28: Finish points, power and SD tiers (Quiet Speculation / Karol-style metrics)
**Status:** accepted (owner, 2026-12-10, plan step 1 of the multi-source work). A second view of
the meta, built from finishes, to sit beside the matchup-based sleeper score (D18) and to compare
with published reports.
- **Finish points per public deck** (`int_deck_points`):
  - MTGO Challenge-style events (Challenge, Qualifier, Showcase, other top-32 events): Top 8 = 3,
    Top 16 = 2, Top 32 = 1, plus 1 for 200+ players and 2 for 400+. **The cache publishes only
    the top 32 of a Challenge and its player_count is that 32**, so the size bonus never fires on
    cache data today.
  - MTGO Preliminary: 3/4/5 wins = 1/2/3. **The cache has no Preliminaries** (none in 12 months),
    so the rule is ready but scores nothing yet.
  - Paper: only the **Top 8** score, by field size: <=32 = 1, 33-128 = 2, 129-512 = 3, 512+ = 4,
    Pro Tour = 5 (name contains "Pro Tour"). See below for why this differs from QS.
  - MTGO League 5-0s score 0 and are left out unless `include_leagues = 1` (then 1 point each):
    Wizards picks which 5-0 lists get published.
- **Metrics** (`meta_power`, per week and per month, per platform, over `history_window_days`):
  population = scoring results, share = population / all scoring results, power = sum of points,
  avg_points = power / population, baseline = all power / all population, outperform =
  avg_points - baseline (the finish-based sleeper signal: high avg_points on low population).
  Unknown decks count in totals and baseline but get no tier.
- **SD tiers** (Quiet Speculation's method, checked against its November 2026 article): per
  (period, platform), the mean and sample SD of population (or power) over **all named
  archetypes**, each rounded to a whole number (up, unless the decimal is below .20). With
  start = rounded mean and step = rounded SD: tier 3 is start to start + step, tier 2 the next
  step, tier 1 from start + 2*step + 2; below start is untiered. QS removes unspecified "outliers"
  before the statistics; we don't. QS tiers ~120 distinct decks, we ~32 archetypes plus Unknown,
  so our mean is higher and fewer archetypes make the list.
- **Paper differs from QS on purpose:** QS gives every *reported* paper deck size-based points,
  because its sources mostly report only top finishes. Ours list every deck of large events, so
  scoring all of them would swamp MTGO; we score the paper Top 8 only.
- **Composite:** `meta_tiers` averages the MTGO population, MTGO power, paper population and paper
  power tiers, counting a missing tier as 4 (the same as QS's average of the MTGO and paper
  averages).
- New tables only; no existing column or metric changes.

### D29: External meta reports, starting with Karol's weekly MTGO breakdown
**Status:** accepted (owner, 2026-12-10, plan step 2 of the multi-source work). Compare our
shares with a published weekly report, both to sanity-check the pipeline and as archetype QA.
- **Source:** Karol Małota's *MTGO Modern Breakdown* (tribalflamesinyourface.substack.com), via
  its RSS feed, which carries the full post. Each deck block has one regular stats line, so a
  regex parser is enough (no model pass). Older posts in a different layout are skipped.
- **Numbers only:** report text is the author's work and the repo is public (D13), so we store
  only parsed numbers (`raw.ext_report`, `raw.ext_deck_stat`, `raw.ext_card_change`) in the
  warehouse, print nothing from posts, and commit only a synthetic fixture. Personal use, like D15.
- **Polite fetching:** robots.txt honoured, a descriptive User-Agent with the repo URL (no
  personal contact), >= 3 s between requests, ETag / If-Modified-Since kept in `raw.ext_fetch`,
  and a post whose content hash is unchanged is skipped. It runs inside `daily-ingest` rather than
  on a separate Tuesday schedule: an unchanged feed costs one conditional request.
- **Week:** the ISO week in "Pilot moves, week A to B" (B), else the week before publication.
- **Mapping:** `seeds/deck_alias.csv` maps report deck names to ours, many-to-many (Karol's Tron
  = our Colorless Tron + Eldrazi Tron, summed). `match` is exact / approx / none; a row with no
  archetype acknowledges a deck we have no rule for, so the unmapped-deck check stays quiet.
- **Comparison:** `ext_share_comparison` compares against our MTGO Challenge Top 32 lists that
  week (Unknown in the denominator) and flags |gap| > `ext_gap_flag_pts` (2). Karol rounds to
  whole percents, so gaps under ~1 point are noise. On real data (Nov 2026) most decks are within
  1-2 points; Esper Blink (+5 to +9) and Boros Energy (-3) are flagged.
- **Dropped from the original plan:** an mtgdecks.net scrape (their numbers are their analysis,
  their paper events overlap ours) and an LLM pass over prose.
- **Open problem (2026-12-10):** the first live run got **403 Forbidden** for the feed from GitHub's
  runners (robots.txt allowed it; the same request works from a cloud session), likely Substack
  blocking datacenter IPs. We don't disguise the client. The workflow step now only warns.
  Options for the owner: run `metalytics reports` from a home machine or a cloud session against
  MotherDuck, or ask the author for another feed.
- New tables only; no existing column or metric changes.

### D30: Reconcile archetype rules against MTGOFormatData
**Status:** accepted (owner asked to "reconcile deck types", 2026-12-10). New names are
`name_status = likely` until the owner confirms them.
- **Reference:** [Badaro/MTGOFormatData](https://github.com/Badaro/MTGOFormatData) (MIT; the
  Modern folder is maintained by Jiliac, 134 archetypes, last commit 2026-11-23), the archetype
  definitions behind MTGOArchetypeParser. A research script (not committed) re-implemented its
  condition types (InMainboard, OneOrMore..., DoesNotContain...) and fallbacks, classified our
  35k decks from the last 180 days, and cross-tabbed its labels against ours.
- **Findings:** most of our archetypes match one of theirs at 95-100%. Exceptions:
  - Our **Esper Blink** was a catch-all: 43% Goryo's Vengeance, 40% Blink, 7% Energy.
  - **Jeskai Energy** lists with Ephemerate + Solitude fell into Esper Blink (Esper Blink's rule
    had a lower priority number than Boros Energy's).
  - 3.3k Unknown decks included Neobrand, Samwise, Hollow One, Cosmogoyf Fling, Mill, Merfolk,
    Phoenix and Indomitable Creativity, all with clean signature cards.
  - Their Ponza rule (two land-destruction spells) covers about a third of our Azorius Control
    (Karol's "Prison", built around Erode); left as is.
  - They have no Moonshadow rule yet (newer deck), so ours stays.
- **Changes:** Goryo's Vengeance (priority 107) and Boros Energy (moved to 109) now come ahead of
  Esper Blink (110). Eight archetypes ported from their conditions (priorities 180-194, after
  every older rule, so a deck an older rule claims keeps its label). Each agrees with their label
  on 99-100% of the decks it takes.
- **Effect:** 180-day Unknown 9.5% -> 4.2% (12 months: 4.7%). The Karol comparison (D29) no
  longer flags any deck: Blink +0.5 / +1.7 pts, Energy -0.1 / +0.5, Goryo +0.1. No sleeper label
  changes.
- **Not adopted:** their full rule set as our classifier. Our seed can't express
  DoesNotContain, and their generic Control / Wizards / Midrange rules depend on it. Revisit if
  the owner wants their names wholesale.

### D31: Ad-hoc analyses live in a separate notebook repo
**Status:** accepted (owner, 2026-12-17).
- **What:** exploratory and portfolio analyses live in
  [metalytics_analyses](https://github.com/rpmcdougall/metalytics_analyses) (marimo notebooks),
  not here. This repo stays the pipeline: ingestion, dbt models, marts, checks, Dives.
- **Contract:** notebooks read the warehouse read-only, marts first. They may read
  `intermediate.*`, but those tables aren't a contract, so each analysis lists the tables it reads.
  Renaming an intermediate column here doesn't need a decision entry, but check that repo.
- **Promotion path:** a metric an analysis shows to be worth keeping becomes a dbt model here,
  with a test against `tests/reference.py`. Notebooks don't keep a second copy of pipeline logic.
  Example: the sleeper backtest needs an `as_of` var on the windows here, not a reimplementation
  of the windows in a notebook.
- **Privacy:** that repo is public too (D13, D15). Its `q()` helper refuses results with player
  columns, marimo stores no outputs in the notebook files, and its CI runs every notebook against
  this repo's made-up fixtures only.
- **Why not a `notebooks/` folder here:** this repo's CI, guard rails and review flow are about
  the data contract. Notebooks move faster and break more often, and as a portfolio they read
  better on their own.

### D32: Point-in-time rebuilds with an `as_of` var
**Status:** accepted (owner chose this over a history mart, 2026-12-17).
- **What:** `as_of` (default `""`, meaning all data). When set, `int_tournaments` keeps events that
  started on or before that day. `int_standings`, `int_decklists` and `int_matches` keep only those
  events' rows, and `int_archetype_status` / `int_deck_archetypes` ignore bans announced later.
  Every window downstream is already anchored on `max(start_at)` (D20, D21), so it moves with it.
- **Why:** to backtest the sleeper score (metalytics_analyses 05): score as of week T, then
  compare with what happened after T. A `sleeper_score_history` mart would serve the app better,
  but it changes the mart contract; revisit once the backtest shows the score is worth tracking.
- **Not covered:** the archetype rules seed is current (no `rules_version`), so names created
  later are applied with hindsight. External reports (`raw.ext_*`) aren't cut.
- **How to use:** on a scratch copy of the database, never on MotherDuck from a dev shell:
  `METALYTICS_DB_PATH=/tmp/x.duckdb uv run metalytics build --var as_of=2026-09-01`.
- Default behaviour is unchanged: with `as_of = ""` the models compile to the same SQL as before.
