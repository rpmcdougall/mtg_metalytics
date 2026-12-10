"""Card colours from Scryfall's bulk data -> seeds/card_colors.csv (D27).

Run by hand (`metalytics refresh-card-colors`) after a new set lands, then commit the CSV.
Scryfall's "Oracle Cards" bulk file has one object per card; we keep only cards that are
Modern legal or banned (banned cards still appear in the 12-month history).

This is I/O only: the seed keeps Scryfall's own fields (colours, mana cost, front-face type line)
and SQL (models/intermediate/int_card_colors.sql) decides which colours a card needs to be cast.
Scryfall asks API clients to send a User-Agent and Accept header, and to use bulk files rather
than per-card calls; the bulk file is refreshed daily, so a manual refresh is plenty.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import logging
from collections.abc import Iterable, Iterator
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

BULK_URL = "https://api.scryfall.com/bulk-data/oracle-cards"
HEADERS = {"User-Agent": "mtg-metalytics/0.1", "Accept": "application/json"}
KEEP_LEGALITIES = {"legal", "banned"}
COLOR_ORDER = "WUBRG"
SEED_COLUMNS = ["card_key", "card_name", "colors", "mana_cost", "type_line"]


def _ordered(colors: Iterable[str] | None) -> str:
    """Scryfall colour list -> WUBRG-ordered string ('' for colourless)."""
    got = set(colors or [])
    return "".join(c for c in COLOR_ORDER if c in got)


def to_row(card: dict) -> dict | None:
    """One Scryfall card object -> one seed row, or None if it isn't Modern legal/banned.

    Double-faced and modal cards keep colours and cost on their faces, not on the card, so we
    fall back to the front face. Split and adventure cards keep them on the card
    ("{1}{R} // {1}{U}"), which is what we want: either half can be cast.
    """
    if card.get("legalities", {}).get("modern") not in KEEP_LEGALITIES:
        return None
    front = (card.get("card_faces") or [{}])[0]
    colors = card.get("colors")
    if colors is None:
        colors = front.get("colors")
    mana_cost = card.get("mana_cost")
    if mana_cost is None:
        mana_cost = front.get("mana_cost", "")
    # a double quote inside a field breaks dbt-duckdb's seed loader (it sniffs no escape char);
    # only a few novelty names have one (Dr. Leonard "Bones" McCoy), none played in Modern
    name = card["name"].replace('"', "")
    # same normalisation as staging card_key: lower-case front face of DFC / split names
    key = name.split(" // ")[0].strip().lower()
    return {
        "card_key": key,
        "card_name": name,
        "colors": _ordered(colors),
        "mana_cost": mana_cost or "",
        # every face ("Sorcery // Land"): SQL reads the front face and spots land backs
        "type_line": card.get("type_line") or front.get("type_line", ""),
    }


def iter_rows(lines: Iterable[str]) -> Iterator[dict]:
    """JSONL lines -> seed rows, one per card_key (the first card wins if two share a key)."""
    seen: set[str] = set()
    for line in lines:
        if not line.strip():
            continue
        row = to_row(json.loads(line))
        if row and row["card_key"] not in seen:
            seen.add(row["card_key"])
            yield row


def download_lines(transport: httpx.BaseTransport | None = None) -> Iterator[str]:
    """Fetch the bulk index, then the gzipped JSONL it points at."""
    with httpx.Client(
        headers=HEADERS, timeout=httpx.Timeout(120.0), transport=transport, follow_redirects=True
    ) as http:
        info = http.get(BULK_URL)
        info.raise_for_status()
        url = info.json()["jsonl_download_uri"]
        log.info("downloading %s", url)
        resp = http.get(url)
        resp.raise_for_status()
        data = resp.content
    if data[:2] == b"\x1f\x8b":  # gzip magic; httpx may already have decoded it
        data = gzip.decompress(data)
    yield from io.StringIO(data.decode("utf-8"))


def write_seed(rows: Iterable[dict], path: Path) -> int:
    """Write rows sorted by card_key (stable diffs between refreshes). Returns the row count."""
    ordered = sorted(rows, key=lambda r: r["card_key"])
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SEED_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(ordered)
    return len(ordered)
