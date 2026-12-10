"""External meta reports (D29): Karol feed parser, landing, polite fetching, comparison mart."""

from datetime import date, datetime, timedelta

import httpx
import pytest

from mtg_metalytics import checks, reports
from tests import reference as ref
from tests.conftest import FIXTURE_VARS, FIXTURES, dbt_run, rows

FEED = (FIXTURES / "karol_feed.xml").read_text()
REPORT_ID = "karol:https://example.substack.com/p/week-49"


def test_parse_feed_reads_stats_cards_and_radar():
    rs = reports.parse_feed(FEED)
    # the non-breakdown post and the old-layout breakdown are ignored
    assert [r.report_id for r in rs] == [REPORT_ID]
    r = rs[0]
    assert r.published_at == datetime(2026, 12, 8, 13, 7, 53)
    assert (r.window_start, r.window_end) == (date(2026, 11, 30), date(2026, 12, 6))
    stats = {(d, lvl, m): v for d, lvl, _fam, m, v in r.deck_stats}
    assert stats[("Aggro", "archetype", "share")] == 35
    assert stats[("Energy", "deck", "share")] == 13
    assert stats[("Energy", "deck", "share_change")] == -0.5  # Unicode minus
    assert stats[("Energy", "deck", "events_present")] == 12
    assert stats[("Energy", "deck", "events_total")] == 12
    assert stats[("Energy", "deck", "top8")] == 8
    assert stats[("Energy", "deck", "pilots")] == 30
    assert stats[("Tron", "deck", "share")] == 6
    assert stats[("Esper Ketra", "deck", "on_radar")] == 1
    assert not any(d.startswith("Rogue") for d, *_ in r.deck_stats)
    assert {f for d, _lvl, f, *_ in r.deck_stats if d == "Tron"} == {"Ramp"}
    assert r.card_changes == [
        ("Energy", "Prismatic Ending", "side", 12.0, 42.0),
        ("Energy", "Blood Moon", None, 59.0, 31.0),
        ("Energy", "Grafdigger’s Cage", "main", 66.0, 31.0),
        ("Mystery Deck", "Stormchaser’s Talent", None, 34.0, 3.0),
        ("Goryo’s Vengeance", "Clarion Conqueror", "side", 66.0, 22.0),
    ]


@pytest.mark.parametrize(
    ("week", "published", "start"),
    [
        (49, date(2026, 12, 8), date(2026, 11, 30)),
        (53, date(2027, 1, 5), date(2026, 12, 28)),  # a January post about the last 2026 week
        (1, date(2027, 1, 12), date(2027, 1, 4)),
    ],
)
def test_iso_week_window(week, published, start):
    assert reports.iso_week_window(week, published) == (start, start + timedelta(days=6))


def test_land_skips_unchanged_and_relands_changed(con):
    rs = reports.parse_feed(FEED)
    assert reports.land(con, rs) == (1, 0)
    assert reports.land(con, rs) == (0, 1)
    n = con.execute("select count(*) from raw.ext_deck_stat").fetchone()[0]
    edited = reports.parse_feed(FEED.replace("13%", "14%"))
    assert reports.land(con, edited) == (1, 0)
    assert con.execute("select count(*) from raw.ext_report").fetchone()[0] == 1
    assert con.execute("select count(*) from raw.ext_deck_stat").fetchone()[0] == n
    share = con.execute(
        "select value from raw.ext_deck_stat where source_deck = 'Energy' and metric = 'share'"
    ).fetchone()[0]
    assert share == 14


def _client(handler):
    return reports.PoliteClient(transport=httpx.MockTransport(handler), delay=0)


def test_fetch_respects_robots_txt(con):
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /feed\n")
        raise AssertionError("fetched a disallowed URL")

    with pytest.raises(PermissionError):
        reports.fetch_feed(con, _client(handler), "https://example.com/feed")


def test_fetch_uses_conditional_get(con):
    seen = []

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        seen.append(dict(req.headers))
        if req.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text=FEED, headers={"ETag": '"v1"'})

    client = _client(handler)
    assert reports.fetch_feed(con, client, "https://example.com/feed") == FEED
    assert reports.fetch_feed(con, client, "https://example.com/feed") is None
    assert seen[0]["user-agent"] == reports.USER_AGENT
    assert "if-none-match" not in seen[0]


def test_run_lands_feed(con):
    def handler(req):
        return (
            httpx.Response(404) if req.url.path == "/robots.txt" else httpx.Response(200, text=FEED)
        )

    assert reports.run(con, _client(handler)) == (1, 0)


# our Challenge Top 32 lists in week 49 (2026-11-30 .. 12-06): 50 in total
OUR_LISTS = {"Boros Energy": 8, "Colorless Tron": 2, "Eldrazi Tron": 2, "Unknown": 20, "Other": 18}


def _our_decks(con):
    con.execute(
        "create or replace table intermediate.int_deck_points ("
        " tournament_id varchar, player_key varchar, archetype varchar, platform varchar,"
        " event_type varchar, start_at timestamp, standing integer, points integer)"
    )
    vals, i = [], 0
    for arch, n in OUR_LISTS.items():
        for _ in range(n):
            i += 1
            vals.append(("c1", f"p{i}", arch, "mtgo", "challenge", "2026-12-02", 1 + i % 32, 1))
    # excluded: outside the top 32, a League, paper, and the week before
    vals += [
        ("c1", "x1", "Boros Energy", "mtgo", "challenge", "2026-12-02", 33, 0),
        ("l1", "x2", "Boros Energy", "mtgo", "league", "2026-12-02", None, 0),
        ("p1", "x3", "Boros Energy", "paper", "paper", "2026-12-02", 1, 3),
        ("c0", "x4", "Boros Energy", "mtgo", "challenge", "2026-11-29", 1, 3),
    ]
    con.executemany("insert into intermediate.int_deck_points values (?,?,?,?,?,?,?,?)", vals)


def test_ext_share_comparison_matches_reference(con):
    reports.land(con, reports.parse_feed(FEED))
    _our_decks(con)
    dbt_run(
        con,
        FIXTURE_VARS,
        select=["deck_alias", "stg_ext__reports", "stg_ext__deck_stats", "ext_share_comparison"],
    )
    got = {r["source_deck"]: r for r in rows(con, "select * from marts.ext_share_comparison")}
    assert set(got) == {"Energy", "Tron", "Mystery Deck"}  # decks only, no archetype rows

    energy = got["Energy"]
    ours, gap, flag = ref.ext_share_comparison(13, 8, 50)
    assert energy["archetypes"] == "Boros Energy" and energy["match"] == "exact"
    assert (energy["our_lists"], energy["week_lists"]) == (8, 50)
    assert energy["our_share"] == pytest.approx(ours)
    assert energy["gap_pts"] == pytest.approx(gap)
    assert energy["is_flagged"] is flag is True  # 16% vs 13%

    tron = got["Tron"]  # one report deck, two of our archetypes: shares add
    ours, gap, flag = ref.ext_share_comparison(6, 4, 50)
    assert tron["archetypes"] == "Colorless Tron + Eldrazi Tron" and tron["match"] == "approx"
    assert tron["our_share"] == pytest.approx(ours)
    assert tron["is_flagged"] is flag is False  # 8% vs 6%: within 2 points

    mystery = got["Mystery Deck"]
    assert mystery["is_mapped"] is False
    assert mystery["our_share"] is None and mystery["is_flagged"] is False


def test_unmapped_report_decks_lists_new_names(con):
    reports.land(con, reports.parse_feed(FEED))
    dbt_run(con, FIXTURE_VARS, select=["deck_alias", "stg_ext__reports", "stg_ext__deck_stats"])
    assert checks.unmapped_report_decks(con) == ["karol/Mystery Deck"]


def test_card_changes_staging_normalises_card_key(con):
    reports.land(con, reports.parse_feed(FEED))
    dbt_run(con, FIXTURE_VARS, select=["stg_ext__reports", "stg_ext__card_changes"])
    got = {r["card"]: r for r in rows(con, "select * from staging.stg_ext__card_changes")}
    assert got["Grafdigger’s Cage"]["card_key"] == "grafdigger's cage"
    assert got["Prismatic Ending"]["pct_change"] == 30
