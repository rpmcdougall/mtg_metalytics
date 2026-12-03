from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from mtg_metalytics import db, ingest, runner
from mtg_metalytics.config import DEFAULT_VARS

FIXTURES = Path(__file__).parent / "fixtures"
TOURNAMENTS_JSON = FIXTURES / "topdeck_tournaments.json"

# The fixture is tiny, so lower the thresholds that would otherwise hide every matchup.
FIXTURE_VARS = {**DEFAULT_VARS, "min_matches": 1, "top_n": 2, "shrinkage_k": 0}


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


MM_COLUMNS = (
    "archetype, opponent_archetype, wins, losses, draws, matches, win_rate,"
    " prior_k, win_rate_shrunk, win_rate_shrunk_var"
)


def create_matchup_matrix(con, counts: dict, k: float = 0.0) -> None:
    """marts.matchup_matrix from {(a, b): (wins, losses, draws)} with the D22 shrinkage columns
    computed for a given prior strength k (k = 0: raw rates and D18 sampling variance)."""
    vals = []
    for (a, b), (w, l_, d) in counts.items():
        n = w + l_ + d
        p = (w + 0.5 * d) / n
        if k == 0:
            shrunk, var = p, max((w + 0.25 * d) / n - p * p, 0) / n
        else:
            al, be = w + 0.5 * d + k / 2, l_ + 0.5 * d + k / 2
            shrunk, var = al / (al + be), al * be / ((al + be) ** 2 * (al + be + 1))
        vals.append(f"('{a}', '{b}', {w}, {l_}, {d}, {n}, {p}, {k}, {shrunk}, {var})")
    body = f"select * from (values {', '.join(vals)}) t({MM_COLUMNS})" if vals else None
    if body is None:
        con.execute(
            "create or replace table marts.matchup_matrix (archetype varchar,"
            " opponent_archetype varchar, wins int, losses int, draws int, matches int,"
            " win_rate double, prior_k double, win_rate_shrunk double, win_rate_shrunk_var double)"
        )
    else:
        con.execute(f"create or replace table marts.matchup_matrix as {body}")
