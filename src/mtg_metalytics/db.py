"""Connection handling: MotherDuck when MOTHERDUCK_TOKEN is set, local DuckDB file otherwise."""

from __future__ import annotations

import duckdb

from mtg_metalytics.config import Settings
from mtg_metalytics.decklistcache import CACHE_DDL
from mtg_metalytics.reports import EXT_DDL

SCHEMAS = ("raw", "seeds", "staging", "intermediate", "marts")

RAW_DDL = """
create table if not exists raw.tournaments (
    tournament_id varchar not null,   -- TopDeck TID; natural key, upserted on re-ingest
    start_date    timestamp,          -- tournament start (from payload), drives incremental loads
    ingested_at   timestamp not null, -- when this version of the payload was landed
    payload       json not null       -- full API object, untouched
)
"""


def connect(settings: Settings) -> duckdb.DuckDBPyConnection:
    if settings.uses_motherduck:
        # duckdb's motherduck extension reads the token from the environment / config.
        con = duckdb.connect("md:", config={"motherduck_token": settings.motherduck_token})
        con.execute(f'create database if not exists "{settings.motherduck_database}"')
        con.execute(f'use "{settings.motherduck_database}"')
    else:
        settings.local_db_path.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(settings.local_db_path))
    init_schemas(con)
    return con


def init_schemas(con: duckdb.DuckDBPyConnection) -> None:
    for schema in SCHEMAS:
        con.execute(f"create schema if not exists {schema}")
    con.execute(RAW_DDL)
    con.execute(CACHE_DDL)
    for ddl in EXT_DDL:
        con.execute(ddl)
