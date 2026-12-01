# Project skills

## Vendored: AltimateAI data-engineering-skills (MIT)

Source: https://github.com/AltimateAI/data-engineering-skills @ `d6a2faa` (`skills/dbt/*`).
License: [LICENSE-altimateai](LICENSE-altimateai).

| Skill | Use for |
|---|---|
| `creating-dbt-models` | new model in any layer |
| `dbt-model-enhancement` | scoped change to one existing model |
| `debugging-dbt-errors` | build failures and wrong output |
| `developing-incremental-models` | incremental materialisation decisions |
| `documenting-dbt-models` | model and column docs |
| `migrating-sql-to-dbt` | moving legacy SQL into layered models |
| `refactoring-dbt-models` | restructuring models, with downstream impact checks |
| `testing-dbt-models` | data-quality tests |

**Copies are unmodified.** Don't edit them here. Re-copy from upstream to update and bump the SHA
above. Project-specific adaptations (this repo runs a dbt-shaped runner, not dbt) live in
`CLAUDE.md` → "Using the dbt skills here".

Not vendored, on purpose:
- `snowflake/*`, `mssql-to-snowflake-dbt-migration`: Snowflake-specific.
- `databricks/*`: Databricks SQL tuning, not relevant to DuckDB/MotherDuck.
- `altimate-code`: hands work off to a third-party CLI agent (npm install) and tells Claude
  to prefer it over its own tools for anything data-related.
