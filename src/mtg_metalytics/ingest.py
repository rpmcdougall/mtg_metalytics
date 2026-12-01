"""TopDeck.gg v2 ingest -> raw.tournaments.

Lands each tournament object exactly as the API returns it. Idempotent on tournament ID
(delete + insert in one transaction, so it works on both local DuckDB and MotherDuck).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta

import duckdb
import httpx

from mtg_metalytics.config import FORMAT, GAME, TOPDECK_URL

log = logging.getLogger(__name__)

# Re-fetch this much history on incremental runs: standings/decklists get filled in after events.
INCREMENTAL_LOOKBACK = timedelta(days=7)
DEFAULT_BACKFILL = timedelta(days=60)
# Standings fields to request. "decklist" brings deckObj with it (confirmed in the default set).
STANDINGS_COLUMNS = ("name", "id", "decklist", "wins", "draws", "losses")
# Observed 2026-12-01: two runs got 429 on the 6th back-to-back request and 30s of backoff wasn't
# enough. Pace requests; the limit itself is unknown (the 429 log line records any Retry-After).
MIN_REQUEST_INTERVAL = 12.0
# Request windows are chunked so a single response never gets huge.
CHUNK = timedelta(days=7)


class TopDeckClient:
    def __init__(
        self,
        api_key: str,
        *,
        url: str = TOPDECK_URL,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 6,
        backoff_seconds: float = 5.0,
        max_backoff_seconds: float = 120.0,
        min_interval_seconds: float = MIN_REQUEST_INTERVAL,
        sleep=time.sleep,
        clock=time.monotonic,
    ) -> None:
        self.url = url
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.min_interval_seconds = min_interval_seconds
        self._sleep = sleep  # injectable so tests don't wait
        self._clock = clock
        self._last_request: float | None = None
        # TopDeck expects the raw key in the Authorization header (no "Bearer" prefix).
        self._http = httpx.Client(
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            timeout=httpx.Timeout(60.0),
            transport=transport,
        )

    def fetch(self, start: datetime, end: datetime) -> list[dict]:
        body = {
            "game": GAME,
            "format": FORMAT,
            "start": int(start.timestamp()),
            "end": int(end.timestamp()),
            "rounds": True,
            # Confirmed 2026-12-01: without `columns`, standings come back with no player name or
            # id, so standings can't be joined to pairings. TODO(api): these column names are
            # unverified; a rejection now fails loudly with TopDeck's error body (see below).
            "columns": list(STANDINGS_COLUMNS),
        }
        for attempt in range(self.max_retries + 1):
            self._pace()
            resp = self._http.post(self.url, json=body)
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == self.max_retries:
                    raise httpx.HTTPStatusError(
                        f"TopDeck {resp.status_code} after {attempt} retries: {resp.text[:300]}",
                        request=resp.request,
                        response=resp,
                    )
                wait = self._retry_wait(resp, attempt)
                log.warning(
                    "TopDeck %s (Retry-After=%s, body=%r), retrying in %.0fs",
                    resp.status_code,
                    resp.headers.get("Retry-After"),
                    resp.text[:120],
                    wait,
                )
                self._sleep(wait)
                continue
            if resp.is_error:
                # 4xx: surface the API's validation message (contains no secrets: the key is
                # only in the request header) instead of a bare status code.
                raise httpx.HTTPStatusError(
                    f"TopDeck {resp.status_code}: {resp.text[:500]}",
                    request=resp.request,
                    response=resp,
                )
            data = resp.json()
            if not isinstance(data, list):
                raise ValueError(f"Expected a JSON array of tournaments, got {type(data).__name__}")
            return data
        raise RuntimeError("unreachable")

    def _pace(self) -> None:
        """Keep at least min_interval_seconds between requests (TopDeck rate-limits bursts)."""
        if self._last_request is not None:
            gap = self.min_interval_seconds - (self._clock() - self._last_request)
            if gap > 0:
                self._sleep(gap)
        self._last_request = self._clock()

    def _retry_wait(self, resp: httpx.Response, attempt: int) -> float:
        """Honour a numeric Retry-After header; otherwise capped exponential backoff."""
        header = resp.headers.get("Retry-After", "")
        if header.strip().isdigit():
            return min(float(header), self.max_backoff_seconds)
        return min(self.backoff_seconds * 2**attempt, self.max_backoff_seconds)

    def fetch_range(self, start: datetime, end: datetime) -> Iterator[list[dict]]:
        for chunk_start, chunk_end in date_chunks(start, end, CHUNK):
            log.info("Fetching %s -> %s", chunk_start.date(), chunk_end.date())
            yield self.fetch(chunk_start, chunk_end)


def date_chunks(
    start: datetime, end: datetime, size: timedelta
) -> Iterator[tuple[datetime, datetime]]:
    cur = start
    while cur < end:
        nxt = min(cur + size, end)
        yield cur, nxt
        cur = nxt


def tournament_id(t: dict) -> str:
    # "TID" confirmed against real payloads 2026-12-01.
    tid = t.get("TID") or t.get("id")
    if not tid:
        raise ValueError(f"Tournament without TID: keys={sorted(t)[:10]}")
    return str(tid)


def tournament_start(t: dict) -> datetime | None:
    # "startDate" (unix seconds) confirmed against real payloads 2026-12-01.
    ts = t.get("startDate")
    return datetime.fromtimestamp(ts, tz=UTC).replace(tzinfo=None) if ts else None


def land_raw(con: duckdb.DuckDBPyConnection, tournaments: Iterable[dict]) -> int:
    """Upsert tournaments into raw.tournaments. Returns the number of rows written."""
    now = datetime.now(UTC).replace(tzinfo=None)
    # Deduplicate within the batch too (overlapping chunks can return the same event).
    by_id = {tournament_id(t): t for t in tournaments}
    if not by_id:
        return 0
    rows = [(tid, tournament_start(t), now, json.dumps(t)) for tid, t in by_id.items()]
    con.execute("begin transaction")
    try:
        con.executemany(
            "delete from raw.tournaments where tournament_id = ?", [[r[0]] for r in rows]
        )
        con.executemany("insert into raw.tournaments values (?, ?, ?, ?::json)", rows)
        con.execute("commit")
    except Exception:
        con.execute("rollback")
        raise
    return len(rows)


def resolve_window(
    con: duckdb.DuckDBPyConnection, days: int | None, now: datetime | None = None
) -> tuple[datetime, datetime]:
    """--days N wins; otherwise resume from the latest landed tournament minus a lookback."""
    now = now or datetime.now(UTC)
    if days is not None:
        return now - timedelta(days=days), now
    latest = con.execute("select max(start_date) from raw.tournaments").fetchone()[0]
    if latest is None:
        return now - DEFAULT_BACKFILL, now
    return latest.replace(tzinfo=UTC) - INCREMENTAL_LOOKBACK, now


def run_ingest(con: duckdb.DuckDBPyConnection, client: TopDeckClient, days: int | None) -> int:
    start, end = resolve_window(con, days)
    total = 0
    for batch in client.fetch_range(start, end):
        total += land_raw(con, batch)
    return total


def load_fixture(con: duckdb.DuckDBPyConnection, path: str) -> int:
    """Land a saved API response (JSON array) — used by tests and offline dev."""
    with open(path) as f:
        return land_raw(con, json.load(f))
