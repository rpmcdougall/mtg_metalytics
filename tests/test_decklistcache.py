import shutil
import subprocess
from datetime import date

import pytest

from mtg_metalytics import decklistcache as dc
from tests.conftest import FIXTURES

CACHE_FIXTURE = FIXTURES / "decklistcache"


@pytest.fixture
def cache_repo(tmp_path):
    """A real local git repo with the fixture layout, so clone/sparse-checkout run offline."""
    src = tmp_path / "upstream"
    shutil.copytree(CACHE_FIXTURE, src)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", "main"], cwd=src, check=True)
    subprocess.run([*git, "config", "uploadpack.allowFilter", "true"], cwd=src, check=True)
    subprocess.run([*git, "add", "-A"], cwd=src, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "fixture"], cwd=src, check=True)
    return f"file://{src}"


def test_month_dirs_span_year_boundary():
    assert dc.month_dirs(date(2026, 11, 20), date(2027, 1, 5)) == ["2026/11", "2026/12", "2027/01"]


def test_run_lands_only_modern_in_window(con, cache_repo, tmp_path):
    n = dc.run(con, tmp_path / "clone", days=20, url=cache_repo, today=date(2026, 11, 30))
    ids = sorted(
        r[0] for r in con.execute("select tournament_id from raw.cache_tournaments").fetchall()
    )
    # the Legacy event is skipped; the October GetPaird event is outside a 20-day window
    assert ids == [
        "melee.gg/2026/11/14/modern-weekly-111-2026-11-14",
        "mtgo.com_limited_data/2026/11/15/modern-challenge-32-2026-11-1512345",
        "mtgo.com_limited_data/2026/11/16/modern-league-2026-11-1611337",
    ]
    assert n == 3
    # sparse checkout only materialised the November folders
    assert not (tmp_path / "clone" / "Tournaments" / "GetPaird" / "2026" / "10").exists()


def test_run_is_idempotent_and_refreshes(con, cache_repo, tmp_path):
    clone = tmp_path / "clone"
    dc.run(con, clone, days=90, url=cache_repo, today=date(2026, 11, 30))
    dc.run(con, clone, days=90, url=cache_repo, today=date(2026, 11, 30))  # existing clone path
    assert con.execute("select count(*) from raw.cache_tournaments").fetchone()[0] == 4


def test_incremental_window(con):
    today = date(2026, 11, 30)
    assert dc.resolve_window(con, None, today) == (today - dc.DEFAULT_BACKFILL, today)
    con.execute(
        "insert into raw.cache_tournaments values "
        "('x', 'melee.gg', date '2026-11-20', now()::timestamp, '{}'::json)"
    )
    assert dc.resolve_window(con, None, today)[0] == date(2026, 11, 20) - dc.INCREMENTAL_LOOKBACK
    assert dc.resolve_window(con, 7, today) == (date(2026, 11, 23), today)


@pytest.mark.parametrize(
    ("formats", "expected"),
    [("Modern", True), (["Modern"], True), ("Premodern", False), ("Legacy", False), (None, False)],
)
def test_modern_detection(formats, expected):
    assert dc._is_modern({"Tournament": {"Formats": formats}}) is expected
