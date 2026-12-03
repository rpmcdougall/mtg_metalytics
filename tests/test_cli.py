from typer.testing import CliRunner

from mtg_metalytics import cli
from mtg_metalytics.config import Settings


def _settings(tmp_path, key="k"):
    return Settings(
        topdeck_api_key=key,
        motherduck_token=None,
        motherduck_database="x",
        local_db_path=tmp_path / "t.duckdb",
        decklistcache_dir=tmp_path / "dlc",
    )


def test_one_source_failing_does_not_block_the_other(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "load_settings", lambda: _settings(tmp_path))

    def boom(*a, **k):
        raise RuntimeError("TopDeck 429 after 6 retries")

    monkeypatch.setattr(cli.ingest, "run_ingest", boom)
    monkeypatch.setattr(cli.decklistcache, "run", lambda *a, **k: calls.append("cache") or 7)
    result = CliRunner().invoke(cli.app, ["ingest", "--days", "5"])
    assert result.exit_code == 1
    assert calls == ["cache"]
    assert "decklistcache: landed 7" in result.output
    assert "FAILED topdeck: TopDeck 429" in result.output


def test_missing_topdeck_key_skips_in_all_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "load_settings", lambda: _settings(tmp_path, key=None))
    monkeypatch.setattr(cli.decklistcache, "run", lambda *a, **k: 0)
    result = CliRunner().invoke(cli.app, ["ingest"])
    assert result.exit_code == 0 and "skipping topdeck" in result.output
    # ...but asking for TopDeck explicitly is an error
    result = CliRunner().invoke(cli.app, ["ingest", "--source", "topdeck"])
    assert result.exit_code != 0


def test_load_fixture_accepts_cache_dir(tmp_path, monkeypatch):
    from tests.conftest import FIXTURES

    monkeypatch.setattr(cli, "load_settings", lambda: _settings(tmp_path))
    result = CliRunner().invoke(cli.app, ["load-fixture", str(FIXTURES / "decklistcache")])
    assert result.exit_code == 0, result.output
    assert "Landed 4 Modern cache tournaments" in result.output  # the Legacy file is skipped
