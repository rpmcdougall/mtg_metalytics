from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from mtg_metalytics import db, ingest, runner
from mtg_metalytics.config import DEFAULT_VARS

FIXTURES = Path(__file__).parent / "fixtures"
TOURNAMENTS_JSON = FIXTURES / "topdeck_tournaments.json"

# The fixture is tiny, so lower the thresholds that would otherwise hide every matchup.
FIXTURE_VARS = {**DEFAULT_VARS, "min_matches": 1, "top_n": 2}


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect(":memory:")
    db.init_schemas(c)
    yield c
    c.close()


@pytest.fixture
def built(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """Fixture JSON landed in raw and the whole DAG built."""
    ingest.load_fixture(con, str(TOURNAMENTS_JSON))
    runner.run(con, FIXTURE_VARS)
    return con


def rows(con: duckdb.DuckDBPyConnection, sql: str, params=None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


@pytest.fixture
def built_all(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """Both sources landed (TopDeck fixture + decklistcache fixture) and the whole DAG built."""
    from datetime import date

    from mtg_metalytics import decklistcache

    ingest.load_fixture(con, str(TOURNAMENTS_JSON))
    files = decklistcache.iter_files(
        FIXTURES / "decklistcache", date(2026, 1, 1), date(2026, 12, 31)
    )
    decklistcache.land(con, list(files))
    runner.run(con, FIXTURE_VARS)
    return con
