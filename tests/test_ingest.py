import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from mtg_metalytics import ingest
from tests.conftest import TOURNAMENTS_JSON


def _payload():
    return json.loads(TOURNAMENTS_JSON.read_text())


def test_land_raw_is_idempotent(con):
    data = _payload()
    assert ingest.land_raw(con, data) == 2
    data[0]["tournamentName"] = "Renamed"
    assert ingest.land_raw(con, data) == 2  # re-landing replaces, never duplicates
    assert con.execute("select count(*) from raw.tournaments").fetchone()[0] == 2
    name = con.execute(
        "select payload->>'tournamentName' from raw.tournaments where tournament_id = ?",
        [data[0]["TID"]],
    ).fetchone()[0]
    assert name == "Renamed"


def test_land_raw_dedupes_within_batch(con):
    t = _payload()[0]
    assert ingest.land_raw(con, [t, t]) == 1


def test_land_raw_sets_start_date(con):
    ingest.land_raw(con, _payload())
    got = con.execute("select min(start_date) from raw.tournaments").fetchone()[0]
    assert got == datetime(2026, 11, 7, 17, 0)


def test_tournament_without_id_is_rejected():
    with pytest.raises(ValueError):
        ingest.tournament_id({"tournamentName": "x"})


def test_resolve_window(con):
    now = datetime(2026, 12, 1, tzinfo=UTC)
    # empty raw -> default backfill
    assert ingest.resolve_window(con, None, now) == (now - ingest.DEFAULT_BACKFILL, now)
    # explicit --days wins
    assert ingest.resolve_window(con, 10, now) == (now - timedelta(days=10), now)
    # incremental: latest landed start minus lookback
    ingest.land_raw(con, _payload())
    start, _ = ingest.resolve_window(con, None, now)
    assert start == datetime(2026, 11, 14, 17, tzinfo=UTC) - ingest.INCREMENTAL_LOOKBACK


def test_date_chunks_cover_range_without_gaps():
    s, e = datetime(2026, 1, 1), datetime(2026, 1, 20)
    chunks = list(ingest.date_chunks(s, e, timedelta(days=7)))
    assert chunks[0][0] == s and chunks[-1][1] == e
    assert all(a[1] == b[0] for a, b in zip(chunks, chunks[1:], strict=False))
    assert len(chunks) == 3


def test_client_sends_expected_request_and_retries():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json=_payload())

    client = ingest.TopDeckClient(
        "test-key", transport=httpx.MockTransport(handler), backoff_seconds=0
    )
    start, end = datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 2, tzinfo=UTC)
    out = client.fetch(start, end)
    assert len(out) == 2 and len(calls) == 2
    req = calls[-1]
    assert req.headers["Authorization"] == "test-key"
    body = json.loads(req.content)
    assert body == {
        "game": "Magic: The Gathering",
        "format": "Modern",
        "start": int(start.timestamp()),
        "end": int(end.timestamp()),
        "rounds": True,
        "columns": ["name", "id", "decklist", "wins", "draws", "losses"],
    }


def test_client_rejects_non_list_response():
    client = ingest.TopDeckClient(
        "k", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"error": "x"}))
    )
    with pytest.raises(ValueError):
        client.fetch(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 2, tzinfo=UTC))


def test_run_ingest_lands_all_chunks(con):
    data = _payload()

    def handler(request):
        return httpx.Response(200, json=data)

    client = ingest.TopDeckClient("k", transport=httpx.MockTransport(handler))
    # 20 days -> 3 chunks, same events each time -> still 2 rows thanks to the upsert
    ingest.run_ingest(con, client, days=20)
    assert con.execute("select count(*) from raw.tournaments").fetchone()[0] == 2


def test_client_surfaces_api_error_body():
    client = ingest.TopDeckClient(
        "k",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(400, json={"error": "Invalid column: foo"})
        ),
    )
    with pytest.raises(httpx.HTTPStatusError, match="Invalid column: foo"):
        client.fetch(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 2, tzinfo=UTC))
