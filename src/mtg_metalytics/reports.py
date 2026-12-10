"""External meta reports -> raw.ext_report / raw.ext_deck_stat / raw.ext_card_change (D29).

First source: Karol Małota's weekly "MTGO Modern Breakdown" on Substack (RSS). Each deck block
has one very regular stats line, e.g.

    Energy | Aggro | Weekly change: stable | Share of Challenge Top 32: 13% |
    Change vs last week: −0.5 pp, within normal variation | Event presence: 12/12 |
    Top 8 lists: 8 | Trophies: 0 | Pilots: 30

so plain regex is enough. Only the **numbers** are stored: no prose, no post text, nothing
committed (the repo is public, D13; the reports are their authors' work, personal use like D15).

Polite fetching: robots.txt is honoured, one feed request per run with ETag/If-Modified-Since,
a descriptive User-Agent, and >= 3 s between requests. A post whose content hash is unchanged is
skipped.
"""

from __future__ import annotations

import hashlib
import html
import logging
import re
import time
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime

import duckdb
import httpx

log = logging.getLogger(__name__)

KAROL_SOURCE = "karol"
KAROL_FEED = "https://tribalflamesinyourface.substack.com/feed"
USER_AGENT = "mtg-metalytics/0.1 (+personal use; https://github.com/rpmcdougall/mtg_metalytics)"
MIN_DELAY_SECONDS = 3.0

EXT_DDL = [
    """
create table if not exists raw.ext_report (
    report_id    varchar not null,   -- '<source>:<post link>'
    source       varchar not null,   -- 'karol'
    url          varchar not null,
    title        varchar,
    published_at timestamp,
    window_start date,               -- ISO week the report describes (Mon..Sun)
    window_end   date,
    fetched_at   timestamp not null,
    content_hash varchar not null    -- sha256 of the post body; unchanged -> skipped
)""",
    """
create table if not exists raw.ext_deck_stat (
    report_id   varchar not null,
    source_deck varchar not null,    -- the report's deck name, e.g. 'Energy'
    deck_level  varchar not null,    -- 'deck' | 'archetype' (Karol's 'Aggro (archetype)' rows)
    deck_family varchar,             -- Karol's family: Aggro, Midrange, Combo, ...
    metric      varchar not null,    -- share, share_change, top8, trophies, pilots,
                                     -- events_present, events_total, on_radar
    value       double
)""",
    """
create table if not exists raw.ext_card_change (
    report_id   varchar not null,
    source_deck varchar not null,
    card        varchar not null,
    board       varchar,             -- 'main' | 'side' | null (not stated)
    pct_from    double,              -- share of the deck's lists, 0-100
    pct_to      double
)""",
    """
create table if not exists raw.ext_fetch (
    url           varchar not null,  -- conditional-GET state per feed
    etag          varchar,
    last_modified varchar,
    fetched_at    timestamp not null
)""",
]


def init_tables(con: duckdb.DuckDBPyConnection) -> None:
    for ddl in EXT_DDL:
        con.execute(ddl)


# ---------------------------------------------------------------- parsing


@dataclass
class Report:
    report_id: str
    url: str
    title: str
    published_at: datetime | None
    window_start: date | None
    window_end: date | None
    content_hash: str
    deck_stats: list[tuple[str, str, str | None, str, float]] = field(default_factory=list)
    card_changes: list[tuple[str, str, str | None, float, float]] = field(default_factory=list)


_ITEM = re.compile(r"<item>(.*?)</item>", re.S)
_CDATA = re.compile(r"<!\[CDATA\[|\]\]>")
_NUM = r"([+\-−]?\d+(?:\.\d+)?)"


def _tag(item: str, name: str) -> str | None:
    m = re.search(rf"<{name}>(.*?)</{name}>", item, re.S)
    return html.unescape(_CDATA.sub("", m.group(1))).strip() if m else None


def _lines(body_html: str) -> list[str]:
    """Post HTML -> plain text lines (one per paragraph / list item)."""
    txt = re.sub(r"<(p|li|br|h\d|div)[^>]*>", "\n", body_html)
    txt = html.unescape(re.sub(r"<[^>]+>", "", txt))
    return [re.sub(r"\s+", " ", ln).strip() for ln in txt.split("\n") if ln.strip()]


def _num(s: str) -> float:
    return float(s.replace("−", "-"))


def iso_week_window(week: int, published: date) -> tuple[date, date]:
    """Monday..Sunday of ISO `week`, in the ISO year that ends nearest before `published`."""
    year = published.isocalendar().year
    if week > published.isocalendar().week + 1:  # a January post about late-December data
        year -= 1
    start = date.fromisocalendar(year, week, 1)
    return start, start + timedelta(days=6)


_STATS_FIELDS = {
    "Share of Challenge Top 32": "share",
    "Change vs last week": "share_change",
    "Top 8 lists": "top8",
    "Trophies": "trophies",
    "Pilots": "pilots",
}
# Current layout only (from late Oct 2026); older free-text bullets are skipped:
#   "· Erode: up from 50% to 93% of lists."  "· Spell Snare (main deck): down from 64% to 20% ..."
#   "· Stormchaser’s Talent fell from 34% to 3% ..."
#   other decks: "· Goryo’s Vengeance: Clarion Conqueror (sideboard) dropped from 66% to 22% ..."
_VERB = r"(?:up|down|fell|dropped|rose|grew|climbed|almost disappeared)"
_CARD_TAIL = (
    r"(?P<card>[^:(]+?)\s*(?:\((?P<board>main deck|sideboard)\))?"
    rf"(?::\s*{_VERB}|\s+{_VERB})[^\d:]*?"
    r"from (?P<pct_from>\d+(?:\.\d+)?)% to (?P<pct_to>\d+(?:\.\d+)?)%"
)
_CARD = re.compile(rf"^·\s*{_CARD_TAIL}")
_OTHER_CARD = re.compile(rf"^·\s*(?P<deck>[^:]+?):\s+{_CARD_TAIL}")


def parse_stats_line(line: str) -> tuple[str, str, str | None, dict[str, float]] | None:
    """One deck block's stats line -> (deck, level, family, {metric: value}); None if not one."""
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 4 or not any(p.startswith("Share of Challenge Top 32:") for p in parts):
        return None
    name, family = parts[0], parts[1]
    level = "archetype" if name.endswith("(archetype)") else "deck"
    deck = name.removesuffix("(archetype)").strip()
    metrics: dict[str, float] = {}
    for p in parts[2:]:
        key, _, val = p.partition(":")
        key = key.strip()
        if key in _STATS_FIELDS:
            m = re.search(_NUM, val)
            if m:
                metrics[_STATS_FIELDS[key]] = _num(m.group(1))
        elif key == "Event presence":
            m = re.search(r"(\d+)\s*/\s*(\d+)", val)
            if m:
                metrics["events_present"] = float(m.group(1))
                metrics["events_total"] = float(m.group(2))
    return deck, level, family or None, metrics


def parse_post(body_html: str) -> tuple[int | None, list, list]:
    """Post body -> (ISO week, deck stat rows, card change rows)."""
    week = None
    stats: list[tuple[str, str, str | None, str, float]] = []
    cards: list[tuple[str, str, str | None, float, float]] = []
    current_deck: str | None = None
    section = None
    for ln in _lines(body_html):
        if week is None:
            m = re.search(r"Pilot moves, week \d+ to (\d+)", ln)
            if m:
                week = int(m.group(1))
        parsed = parse_stats_line(ln)
        if parsed:
            deck, level, family, metrics = parsed
            current_deck = deck if level == "deck" else None
            section = None
            stats += [(deck, level, family, k, v) for k, v in metrics.items()]
            continue
        if ln.startswith("Card changes in other decks"):
            section, current_deck = "other_cards", None
        elif ln.startswith("Card changes"):
            section = "cards"
        elif ln.startswith("On the Radar"):
            section, current_deck = "radar", None
        elif not ln.startswith("·"):
            if section in ("radar", "other_cards"):
                section = None  # a caption or the next heading ends these lists
            continue
        else:
            if section == "radar":
                m = re.match(r"^·\s*([^:]+?):", ln)
                if m and len(m.group(1)) <= 40:
                    stats.append((m.group(1).strip(), "deck", None, "on_radar", 1.0))
            elif section in ("cards", "other_cards"):
                m = (_OTHER_CARD if section == "other_cards" else _CARD).match(ln)
                if not m:
                    continue
                deck = m.group("deck") if section == "other_cards" else current_deck
                if not deck:
                    continue
                board = {"main deck": "main", "sideboard": "side"}.get(m.group("board") or "")
                cards.append(
                    (
                        deck.strip(),
                        m.group("card").strip(),
                        board,
                        _num(m.group("pct_from")),
                        _num(m.group("pct_to")),
                    )
                )
    # one value per (deck, level, metric): a deck named twice (e.g. on the radar) keeps the last
    stats = list({(d, lvl, m): (d, lvl, f, m, v) for d, lvl, f, m, v in stats}.values())
    return week, stats, cards


def parse_feed(xml: str) -> list[Report]:
    """RSS feed -> weekly breakdown reports (other posts are ignored)."""
    out = []
    for item in _ITEM.findall(xml):
        title = _tag(item, "title") or ""
        body = _tag(item, "content:encoded")
        link = _tag(item, "link")
        if not body or not link or "Breakdown" not in title:
            continue
        pub = _tag(item, "pubDate")
        published = parsedate_to_datetime(pub).astimezone(UTC).replace(tzinfo=None) if pub else None
        week, stats, cards = parse_post(body)
        if not stats:
            continue  # older posts use a different layout
        start = end = None
        if published:
            # posts land early in the week after the one they describe
            week = week or (published.date() - timedelta(days=7)).isocalendar().week
            start, end = iso_week_window(week, published.date())
        out.append(
            Report(
                report_id=f"{KAROL_SOURCE}:{link}",
                url=link,
                title=title,
                published_at=published,
                window_start=start,
                window_end=end,
                content_hash=hashlib.sha256(body.encode()).hexdigest(),
                deck_stats=stats,
                card_changes=cards,
            )
        )
    return out


# ---------------------------------------------------------------- landing


def land(con: duckdb.DuckDBPyConnection, reports: list[Report]) -> tuple[int, int]:
    """Upsert reports; returns (landed, skipped as unchanged)."""
    init_tables(con)
    landed = skipped = 0
    now = datetime.now(UTC).replace(tzinfo=None)
    for r in reports:
        old = con.execute(
            "select content_hash from raw.ext_report where report_id = ?", [r.report_id]
        ).fetchone()
        if old and old[0] == r.content_hash:
            skipped += 1
            continue
        for t in ("ext_report", "ext_deck_stat", "ext_card_change"):
            con.execute(f"delete from raw.{t} where report_id = ?", [r.report_id])
        con.execute(
            "insert into raw.ext_report values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [r.report_id, KAROL_SOURCE, r.url, r.title, r.published_at, r.window_start,
             r.window_end, now, r.content_hash],
        )  # fmt: skip
        if r.deck_stats:
            con.executemany(
                "insert into raw.ext_deck_stat values (?, ?, ?, ?, ?, ?)",
                [(r.report_id, *s) for s in r.deck_stats],
            )
        if r.card_changes:
            con.executemany(
                "insert into raw.ext_card_change values (?, ?, ?, ?, ?, ?)",
                [(r.report_id, *c) for c in r.card_changes],
            )
        landed += 1
    return landed, skipped


# ---------------------------------------------------------------- fetching


class PoliteClient:
    """httpx client with robots.txt, a fixed User-Agent and a minimum delay between requests."""

    def __init__(
        self, transport: httpx.BaseTransport | None = None, delay: float = MIN_DELAY_SECONDS
    ):
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(30.0),
            transport=transport,
            follow_redirects=True,
        )
        self._delay = delay
        self._last = 0.0
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _wait(self) -> None:
        pause = self._last + self._delay - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        self._last = time.monotonic()

    def allowed(self, url: str) -> bool:
        origin = str(httpx.URL(url).copy_with(path="/", query=None, fragment=None))
        if origin not in self._robots:
            self._wait()
            rp = urllib.robotparser.RobotFileParser()
            resp = self._http.get(origin + "robots.txt")
            # no robots.txt (4xx) = everything allowed; a 5xx = assume disallowed
            if resp.status_code >= 500:
                rp.disallow_all = True
            else:
                rp.parse(resp.text.splitlines() if resp.status_code < 400 else [])
            self._robots[origin] = rp
        return self._robots[origin].can_fetch(USER_AGENT, url)

    def get(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
        if not self.allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        self._wait()
        return self._http.get(url, headers=headers or {})


def fetch_feed(con: duckdb.DuckDBPyConnection, client: PoliteClient, url: str) -> str | None:
    """Conditional GET of the feed; None when the server says it hasn't changed."""
    init_tables(con)
    state = con.execute(
        "select etag, last_modified from raw.ext_fetch where url = ?", [url]
    ).fetchone()
    headers = {}
    if state and state[0]:
        headers["If-None-Match"] = state[0]
    if state and state[1]:
        headers["If-Modified-Since"] = state[1]
    resp = client.get(url, headers)
    if resp.status_code == 304:
        return None
    resp.raise_for_status()
    con.execute("delete from raw.ext_fetch where url = ?", [url])
    con.execute(
        "insert into raw.ext_fetch values (?, ?, ?, ?)",
        [url, resp.headers.get("etag"), resp.headers.get("last-modified"),
         datetime.now(UTC).replace(tzinfo=None)],
    )  # fmt: skip
    return resp.text


def run(con: duckdb.DuckDBPyConnection, client: PoliteClient | None = None) -> tuple[int, int]:
    """Fetch Karol's feed and land new or changed breakdowns. Returns (landed, unchanged)."""
    client = client or PoliteClient()
    xml = fetch_feed(con, client, KAROL_FEED)
    if xml is None:
        return 0, 0
    return land(con, parse_feed(xml))
