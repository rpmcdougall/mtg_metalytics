# CLAUDE.md: conventions for mtg_metalytics

Modern MTG metagame pipeline: TopDeck.gg API → DuckDB/MotherDuck → SQL marts → "sleeper deck" report.
The owner is a data engineer (Python/SQL, Snowflake/Databricks) and often iterates from a phone,
so keep changes small, keep CI green, and keep output readable in narrow terminals.

## Commands
- `uv sync` installs deps. Use `uv add <pkg>` / `uv add --dev <pkg>`, never pip.
- `uv run pytest -q` runs the tests, which must pass offline. Never hit the real API in tests;
  use `httpx.MockTransport` and `tests/fixtures/`.
- `uv run ruff check . && uv run ruff format .` lints and formats (line length 100).
- `uv run metalytics {ingest,load-fixture,build,report}` is the CLI (`src/mtg_metalytics/cli.py`).

## Layout & layering
- `src/mtg_metalytics/`: `config.py` (env + default model vars), `db.py` (connection + raw DDL),
  `ingest.py`, `runner.py`, `report.py`, `cli.py`.
- `models/<schema>/<name>.sql` becomes table `<schema>.<name>`. Schemas: `staging` →
  `intermediate` → `marts`. Raw data lives in `raw.tournaments`, seeds in `seeds.*`.
- **Only staging models may read the raw JSON payload.** Every TopDeck field name lives in staging.
  Intermediate models and marts read staging/intermediate through `{{ ref() }}`.
- Mark unverified API field names with `TODO(api)`.

## SQL conventions
- One `SELECT` per file. No DDL, no trailing semicolon; the runner wraps it in `create or replace table`.
- Use dbt syntax only: `{{ ref('model') }}`, `{{ source('raw','tournaments') }}`,
  `{{ var('name', default) }}`. Keep it dbt-compatible. No other Jinja (the runner is regex-based).
- New vars get a default in `config.DEFAULT_VARS` and in the `var()` call.
- Parenthesise JSON arrows next to comparisons: `x = (j ->> 'k')`. In DuckDB 1.5, `->>` binds
  looser than `=`.
- Use lower-case keywords, CTEs instead of nested subqueries, and a header comment explaining
  grain and logic. Comment any non-obvious formula.
- Grain: `stg_matches` and `int_archetype_matches` have one row per player per match, so
  every match appears twice (mirrored). Aggregate from one seat; don't double count.
- Time windows are anchored on `max(start_at)` in the data, not `now()`, so builds are reproducible.

## Data rules
- Classify decks only through `seeds/archetype_rules.csv`. Lower `priority` wins, and all of an
  archetype's rows must match (mainboard only). Put `UNSURE:` in `notes` for guesses.
- Raw ingest is idempotent on tournament ID (delete + insert in one transaction).
- Attribution is required: show "Data provided by TopDeck.gg" with a link in the README and in any
  UI or report output.

## Secrets
- `TOPDECK_API_KEY` and `MOTHERDUCK_TOKEN` come from env/.env (git-ignored) or GitHub Actions
  secrets. Never commit keys, `.env`, or `*.duckdb` files.
- DuckDB is pinned to the version MotherDuck supports (see `pyproject.toml`). Don't bump it
  without checking MotherDuck's supported versions.

## Testing expectations
- Every new model or formula gets a test. For marts, build small synthetic input tables, run
  `runner.run(con, vars, select=[...])`, and compare against a pure-Python reference
  (`tests/reference.py`).
