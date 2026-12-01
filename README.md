# mtg_metalytics

Modern metagame pipeline that looks for **sleeper decks**: archetypes with a small share of the
meta that still post strong win rates against the most-played decks.

> **Data provided by [TopDeck.gg](https://topdeck.gg).** Tournament, standings, decklist and
> pairing data comes from the TopDeck.gg API. Attribution is required wherever this data or
> anything derived from it is shown.

## Quick start

```bash
uv sync                                   # Python 3.12 + deps
cp .env.example .env                      # add TOPDECK_API_KEY (MOTHERDUCK_TOKEN optional)

uv run metalytics ingest --days 60        # TopDeck.gg -> raw.tournaments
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

Other useful flags: `ingest` with no `--days` resumes from the latest landed tournament
(re-pulling 7 days so late decklists get filled in); `build --select sleeper_score` rebuilds
specific models; `build --var key=value` overrides a model variable; `report --markdown` prints
a markdown table.

**Storage:** if `MOTHERDUCK_TOKEN` is set, everything goes to MotherDuck (database
`MOTHERDUCK_DATABASE`, default `metalytics`). If not, it goes to `./data/metalytics.duckdb`.

## Architecture

```mermaid
flowchart LR
    API["TopDeck.gg v2 API<br/>POST /api/v2/tournaments"] -->|ingest.py<br/>7-day chunks, retries| RAW[(raw.tournaments<br/>payload JSON)]
    SEED[/seeds/archetype_rules.csv/] --> SEEDS[(seeds.archetype_rules)]
    RAW --> STG_T[stg_tournaments]
    RAW --> STG_S[stg_standings]
    RAW --> STG_M[stg_matches]
    STG_S --> STG_D[stg_decklists]
    STG_D --> INT_A[int_deck_archetypes]
    SEEDS --> INT_A
    STG_S --> INT_A
    STG_T --> INT_A
    STG_M --> INT_M[int_archetype_matches]
    INT_A --> INT_M
    INT_A --> MS[meta_share]
    INT_M --> MM[matchup_matrix]
    INT_A --> SS[sleeper_score]
    MM --> SS
    SS --> CLI["metalytics report<br/>Actions job summary"]

    subgraph DuckDB / MotherDuck
      RAW; SEEDS; STG_T; STG_S; STG_M; STG_D; INT_A; INT_M; MS; MM; SS
    end
```

| Layer | Schema | What it holds |
|---|---|---|
| raw | `raw` | `tournaments`: one row per TopDeck tournament ID, untouched `payload` JSON, `ingested_at`. Upserted, so re-ingesting is safe. |
| seeds | `seeds` | `archetype_rules` from `seeds/archetype_rules.csv` |
| staging | `staging` | `stg_tournaments`, `stg_standings`, `stg_decklists` (one row per card per deck per board), `stg_matches` (one row per player per match) |
| intermediate | `intermediate` | `int_deck_archetypes` (deck → archetype), `int_archetype_matches` |
| marts | `marts` | `meta_share`, `matchup_matrix`, `sleeper_score` |

### SQL runner (dbt-shaped)

`models/<schema>/<name>.sql` holds a single `SELECT`. The runner (`src/mtg_metalytics/runner.py`)
saves each one as `<schema>.<name>`. It understands `{{ ref('x') }}`, `{{ source('raw', 't') }}`
and `{{ var('k', default) }}`, works out the dependency order from the `ref` calls, and loads
`seeds/*.csv` as `seeds.*`. Those are dbt's conventions, so moving to dbt-duckdb later mostly means
adding `dbt_project.yml` and a `sources.yml`.

## Archetype classification

`seeds/archetype_rules.csv` has the columns `archetype, card_name, min_copies, priority, notes`.

- Each row is one requirement: the mainboard must have at least `min_copies` of `card_name`.
  Sideboards are ignored.
- A deck matches an archetype only if it meets **all** of that archetype's requirements.
- If a deck matches more than one archetype, the **lowest** `priority` number wins.
- A deck that matches nothing is `Unknown`. A player without a public decklist is left out.
- Card names are matched case-insensitively, using only the front face of double-faced cards.
- Rules marked `UNSURE:` in `notes` are guesses. Check them against current lists.

## The sleeper math

All of it runs over the last `window_days` (default 60) before the **latest tournament in the
data**, not before today, so rebuilding from the same data gives the same numbers.

- **Win rate:** `(wins + 0.5·draws) / matches`, along with a Wilson 95% lower bound.
  The matchup matrix leaves out mirrors and `Unknown`.
- **Effective win rate `wr(a,b)`:** the observed win rate when the pair has at least
  `min_matches` matches (default 10). Otherwise it's 0.5. Mirrors and `Unknown` are always 0.5.
- **`ev_field`** = Σ_b share_b · wr(a,b). `Unknown` counts as part of the field.
- **`ev_top6`**: the same sum over only the `top_n` (default 6) most-played archetypes,
  renormalised so their shares add up to 1.
- **`projected_share`**: 3 rounds (`replicator_rounds`) of replicator dynamics:
  share′(a) ∝ share(a) · EV(a), with EV recomputed against the shifted field each round.
- **`coverage` / `coverage_top6`**: how much of the opposing field (mirror excluded) is backed
  by real matchup data instead of the 0.5 fallback.
- **`is_sleeper`**: outside the top N, `ev_top6 ≥ sleeper_min_ev` (0.52), and
  `coverage_top6 ≥ sleeper_min_coverage` (0.5).

## Scheduled ingest

`.github/workflows/ingest.yml` runs every day at 09:17 UTC, and you can also start it by hand
with an optional `days` backfill. It uses the repository secrets `TOPDECK_API_KEY` and
`MOTHERDUCK_TOKEN`. After building, each run prints the redacted payload shape and the sleeper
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

- The TopDeck response field names (`TID`, `startDate`, `standings[].deckObj`,
  `rounds[].tables[].winner_id`, …) are educated guesses, because the OpenAPI spec could not
  be fetched when this was built. They are all in `models/staging/` and
  `ingest.tournament_id/tournament_start`, each marked `TODO(api)`. Check them against
  <https://topdeck.gg/openapi.json> and save a real response as a fixture.
- Decklists that come only as text or a URL (no `deckObj`) are skipped for now.
- Planned: a Meta Optimizer app and joining personal MTGO logs (mtglog).

---
Data provided by [TopDeck.gg](https://topdeck.gg).
