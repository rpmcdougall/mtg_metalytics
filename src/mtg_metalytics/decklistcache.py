"""Second source: the community MTGODecklistCache (Jiliac fork) -> raw.cache_tournaments.

The cache is a public git repo of JSON files, one per tournament, scraped daily from melee.gg,
mtgo.com and others: Tournaments/<source>/<YYYY>/<MM>/<DD>/<slug>.json. Each file holds
Tournament / Decks / Rounds / Standings (see models/staging/decklistcache/).

We never clone the whole repo: a blobless, sparse, depth-1 clone checks out only the month
folders inside the ingest window, for the sources we use. Only Modern files are landed.

Personal-use only (owner's decision, D15). Raw player names stay in the warehouse; never print
them in public logs (D13).
"""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

log = logging.getLogger(__name__)

CACHE_REPO_URL = "https://github.com/Jiliac/MTGODecklistCache"
# cache folder name -> platform. topdeck.gg is deliberately excluded: we ingest TopDeck directly.
CACHE_SOURCES: dict[str, str] = {
    "melee.gg": "paper",
    "mtgo.com_limited_data": "mtgo",
    "GetPaird": "paper",
    "CardsRealm": "paper",
}
FORMAT = "modern"
# Results get corrected and late events get added after the fact; re-land this much history.
INCREMENTAL_LOOKBACK = timedelta(days=14)
DEFAULT_BACKFILL = timedelta(days=60)

CACHE_DDL = """
create table if not exists raw.cache_tournaments (
    tournament_id varchar not null,   -- '<source>/<YYYY>/<MM>/<DD>/<slug>' (path in the cache)
    source        varchar not null,   -- cache folder, e.g. 'melee.gg'
    event_date    date,               -- from the folder path
    ingested_at   timestamp not null,
    payload       json not null       -- the file as-is
)
"""


@dataclass(frozen=True)
class CacheFile:
    tournament_id: str
    source: str
    event_date: date
    payload: dict


def _git(*args: str, cwd: Path | None = None) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def month_dirs(start: date, end: date) -> list[str]:
    """['2026/10', '2026/11', ...] covering [start, end]."""
    out, cur = [], date(start.year, start.month, 1)
    while cur <= end:
        out.append(f"{cur.year:04d}/{cur.month:02d}")
        cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    return out


def sync_repo(repo_dir: Path, start: date, end: date, url: str = CACHE_REPO_URL) -> None:
    """Shallow, blobless, sparse clone (or refresh) with only the needed month folders."""
    dirs = [f"Tournaments/{src}/{m}" for src in CACHE_SOURCES for m in month_dirs(start, end)]
    if not (repo_dir / ".git").exists():
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--depth", "1", "--filter=blob:none", "--sparse", url, str(repo_dir))
    else:
        _git("fetch", "--depth", "1", "origin", cwd=repo_dir)
        _git("checkout", "--detach", "FETCH_HEAD", cwd=repo_dir)
    _git("sparse-checkout", "set", *dirs, cwd=repo_dir)


def _is_modern(payload: dict) -> bool:
    formats = (payload.get("Tournament") or {}).get("Formats")
    names = formats if isinstance(formats, list) else [formats]
    return any(str(f).strip().lower() == FORMAT for f in names if f)


def iter_files(repo_dir: Path, start: date, end: date) -> Iterator[CacheFile]:
    """Modern tournament files whose folder date is within [start, end]."""
    for source in CACHE_SOURCES:
        base = repo_dir / "Tournaments" / source
        if not base.exists():
            continue
        for path in sorted(base.glob("*/*/*/*.json")):
            yyyy, mm, dd = path.parts[-4:-1]
            try:
                day = date(int(yyyy), int(mm), int(dd))
            except ValueError:
                continue
            if not (start <= day <= end):
                continue
            payload = json.loads(path.read_text())
            if _is_modern(payload):
                tid = f"{source}/{yyyy}/{mm}/{dd}/{path.stem}"
                yield CacheFile(tid, source, day, payload)


def land(con: duckdb.DuckDBPyConnection, files: list[CacheFile]) -> int:
    """Upsert on tournament_id (delete + insert in one transaction)."""
    if not files:
        return 0
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = [(f.tournament_id, f.source, f.event_date, now, json.dumps(f.payload)) for f in files]
    con.execute("begin transaction")
    try:
        con.executemany(
            "delete from raw.cache_tournaments where tournament_id = ?", [[r[0]] for r in rows]
        )
        con.executemany("insert into raw.cache_tournaments values (?, ?, ?, ?, ?::json)", rows)
        con.execute("commit")
    except Exception:
        con.execute("rollback")
        raise
    return len(rows)


def resolve_window(
    con: duckdb.DuckDBPyConnection, days: int | None, today: date | None = None
) -> tuple[date, date]:
    today = today or datetime.now(UTC).date()
    if days is not None:
        return today - timedelta(days=days), today
    latest = con.execute("select max(event_date) from raw.cache_tournaments").fetchone()[0]
    if latest is None:
        return today - DEFAULT_BACKFILL, today
    return latest - INCREMENTAL_LOOKBACK, today


def run(
    con: duckdb.DuckDBPyConnection,
    repo_dir: Path,
    days: int | None,
    url: str = CACHE_REPO_URL,
    today: date | None = None,
) -> int:
    start, end = resolve_window(con, days, today)
    log.info("decklistcache window %s -> %s", start, end)
    sync_repo(repo_dir, start, end, url)
    files = list(iter_files(repo_dir, start, end))
    by_source: dict[str, int] = {}
    for f in files:
        by_source[f.source] = by_source.get(f.source, 0) + 1
    log.info("decklistcache Modern files by source: %s", by_source)
    return land(con, files)
