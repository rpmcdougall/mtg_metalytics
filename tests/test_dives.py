"""Dives as code (D23). The Dive can't be previewed offline, so its SQL is executed here against
the fixture warehouse, its thresholds are checked against the pipeline's, and the deploy logic
is tested against a fake connection."""

import re

import pytest

from mtg_metalytics import dives
from mtg_metalytics.config import DEFAULT_VARS
from tests import reference as ref
from tests.conftest import rows
from tests.test_labels import _run, labelled  # noqa: F401  (pytest fixture reuse)

SLEEPER = next(d for d in dives.discover() if d.name == "sleeper-finder")
SIDEBOARD = next(d for d in dives.discover() if d.name == "sideboard-finder")
QUERY_RE = re.compile(r"useSQLQuery\(`(.*?)`\)", re.DOTALL)
INTERP_RE = re.compile(r"\$\{([^}]*)\}")
DEFAULTS_RE = re.compile(r"const DEFAULTS = \{([^}]*)\}")
# Dive threshold name -> pipeline var (config.DEFAULT_VARS)
VAR_OF = {
    "rareMax": "rare_max_share",
    "fadedPeak": "faded_peak_min",
    "fadedNow": "faded_now_max",
    "risingMax": "rising_max_share",
    "risingGrowth": "rising_min_growth",
    "minEv": "sleeper_min_ev",
    "minLb": "sleeper_min_lb",
}
LABEL_OF = {"Faded": "faded & positioned", "Rising": "rising", "Rare & strong": "rare & strong"}


def _dive_defaults() -> dict:
    body = DEFAULTS_RE.search(SLEEPER.source).group(1)
    return {k.strip(): float(v) for k, v in (kv.split(":") for kv in body.split(","))}


def _render(sql: str, archetype: str = "Boros Energy") -> str:
    defaults = _dive_defaults()

    def sub(m):
        expr = m.group(1).strip()
        if expr.startswith("num(th.") and expr.endswith(")"):
            return repr(defaults[expr[len("num(th.") : -1]])
        if expr.startswith("q(") and expr.endswith(")"):
            return "'" + archetype.replace("'", "''") + "'"
        raise AssertionError(f"unsafe interpolation in Dive SQL: ${{{expr}}}")

    # the warehouse is attached as "metalytics" in MotherDuck; tests use the default catalog
    return INTERP_RE.sub(sub, sql).replace('"metalytics".', "")


def _queries(dive=SLEEPER) -> list[str]:
    found = QUERY_RE.findall(dive.source)
    assert len(found) >= 5
    return found


# --- the component ------------------------------------------------------------------------


def test_metadata_and_resources():
    assert SLEEPER.title == "Modern Sleeper Finder"
    assert "TopDeck.gg" in SLEEPER.description  # attribution
    aliases = {r["alias"] for r in SLEEPER.required_resources}
    assert aliases == {"metalytics"}
    for sql in _queries():
        assert '"metalytics"."' in sql, "queries must be fully qualified with the declared alias"


def test_required_databases_is_one_line_and_stripped():
    lines = [ln for ln in SLEEPER.source.splitlines() if "REQUIRED_DATABASES" in ln]
    assert len(lines) == 1 and lines[0].rstrip().endswith("];")
    assert "REQUIRED_DATABASES" not in SLEEPER.content
    assert "export default function" in SLEEPER.content


def test_attribution_in_ui():
    assert "Data provided by TopDeck.gg" in SLEEPER.source


def test_dive_defaults_mirror_pipeline_vars():
    defaults = _dive_defaults()
    assert set(defaults) == set(VAR_OF)
    for k, var in VAR_OF.items():
        assert defaults[k] == pytest.approx(DEFAULT_VARS[var]), k


def test_every_dive_query_runs_against_the_warehouse(built_all):
    for sql in _queries():
        built_all.execute(_render(sql)).fetchall()  # raises on a bad column / table


def test_likely_names_are_marked():
    """D25: the sleepers query reads name_status and the table marks likely names."""
    assert "name_status" in _queries()[0]
    assert 'r.name_status === "likely"' in SLEEPER.source
    assert "likely archetype name" in SLEEPER.source


def test_interpolations_are_only_num_or_q():
    for sql in _queries():
        for expr in INTERP_RE.findall(sql):
            assert re.fullmatch(r"\s*(num\(th\.\w+\)|q\(current\))\s*", expr), expr


def test_dive_labels_match_the_mart_at_default_thresholds(labelled):  # noqa: F811
    mart = {a: r["sleeper_label"] for a, r in _run(labelled).items()}
    sql = _render(_queries()[0])
    assert "AS label" in sql
    dive = {r["archetype"]: r["label"] for r in rows(labelled, sql)}
    assert {a: LABEL_OF.get(lbl) for a, lbl in dive.items()} == {
        a: lbl for a, lbl in mart.items() if a != "Unknown"
    }
    assert set(dive.values()) == {"Faded", "Rising", "Rare & strong", None}


# --- Sideboard Finder (D26) ---------------------------------------------------------------


def test_sideboard_metadata_resources_and_attribution():
    assert SIDEBOARD.title == "Modern Sideboard Finder"
    assert "TopDeck.gg" in SIDEBOARD.description
    assert {r["alias"] for r in SIDEBOARD.required_resources} == {"metalytics"}
    assert "Data provided by TopDeck.gg" in SIDEBOARD.source
    lines = [ln for ln in SIDEBOARD.source.splitlines() if "REQUIRED_DATABASES" in ln]
    assert len(lines) == 1 and lines[0].rstrip().endswith("];")
    assert "REQUIRED_DATABASES" not in SIDEBOARD.content
    for sql in _queries(SIDEBOARD):
        assert '"metalytics"."' in sql


def test_sideboard_interpolations_are_only_q_of_selections():
    for sql in _queries(SIDEBOARD):
        for expr in INTERP_RE.findall(sql):
            assert re.fullmatch(r"\s*q\((current|opponent|chosen)\)\s*", expr), expr


def test_sideboard_queries_run_against_the_warehouse(built_all):
    for sql in _queries(SIDEBOARD):
        built_all.execute(_render(sql)).fetchall()


def test_sideboard_dive_carries_the_correlation_caveat():
    assert "Correlation, not cause" in SIDEBOARD.source


def test_sideboard_dive_hides_dead_archetypes(built_all):
    built_all.execute(
        "update intermediate.int_archetype_status set is_dead = true"
        " where archetype = 'Boros Energy'"
    )
    found = _queries(SIDEBOARD)
    picker = next(sql for sql in found if "max(c.decks) AS decks" in sql)
    opponents = next(sql for sql in found if "l.opponent_archetype," in sql)
    assert "is_dead" in picker and "is_dead" in opponents
    names = {r[0] for r in built_all.execute(_render(picker)).fetchall()}
    assert "Boros Energy" not in names


# --- deploy logic -------------------------------------------------------------------------


class FakeCon:
    def __init__(self, existing):
        self.existing = existing
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        con = self

        class R:
            def fetchall(self_inner):
                return [(i,) for i in con.existing]

            def fetchone(self_inner):
                return ("11111111-2222-3333-4444-555555555555",)

        return R()


def test_create_when_absent():
    con = FakeCon([])
    out = dives.deploy(con, SLEEPER)
    assert out["action"] == "create" and out["id"].startswith("1111")
    assert any("MD_CREATE_DIVE(title = 'Modern Sleeper Finder'" in s for s in con.sql)
    assert any(
        "required_resources = [{'url': 'md:metalytics', 'alias': 'metalytics'}]" in s
        for s in con.sql
    )
    assert not any("MD_UPDATE" in s for s in con.sql)


def test_update_when_one_exists():
    con = FakeCon(["abc"])
    out = dives.deploy(con, SLEEPER)
    assert out["action"] == "update" and out["id"] == "abc"
    assert any("MD_UPDATE_DIVE_CONTENT(id = 'abc'::UUID" in s for s in con.sql)
    assert any("MD_UPDATE_DIVE_METADATA(id = 'abc'::UUID" in s for s in con.sql)


def test_refuses_duplicate_titles():
    with pytest.raises(ValueError, match="expected 0 or 1"):
        dives.deploy(FakeCon(["a", "b"]), SLEEPER)


def test_dry_run_executes_nothing_and_works_offline():
    con = FakeCon([])
    out = dives.deploy(con, SLEEPER, dry_run=True)
    assert con.sql == ["SELECT id FROM MD_LIST_DIVES() WHERE title = ?"]  # lookup only
    assert out["action"] == "create" and len(out["sql"]) == 2
    assert dives.deploy(None, SLEEPER, dry_run=True)["action"] == "create"
    with pytest.raises(ValueError):
        dives.deploy(None, SLEEPER)


def test_preview_title_and_escaping():
    assert dives.deploy_title(SLEEPER, "feat-x") == "Modern Sleeper Finder:feat-x (Preview)"
    assert dives.sql_str("Sigarda's Aid") == "'Sigarda''s Aid'"
    assert (
        dives.resources_sql([{"url": "md:o'k", "alias": "a"}])
        == "[{'url': 'md:o''k', 'alias': 'a'}]"
    )


def test_sideboard_colour_fit_matches_reference(built_all):
    """The Dive's translate() fit test agrees with tests/reference.card_fits (D27)."""
    fits = next(sql for sql in _queries(SIDEBOARD) if "translate(" in sql)
    colours = rows(
        built_all, "select card_key, cast_colors, hybrid_colors from intermediate.int_card_colors"
    )
    by_key = {r["card_key"]: r for r in colours}
    field = rows(
        built_all,
        "select card_key, card_name from marts.sideboard_cards where archetype = 'All decks'",
    )
    assert field, "fixture warehouse has no field-wide sideboard cards"
    for chosen in ["", "R", "WU", "BG", "WUBRG"]:
        sql = (
            fits.replace("${q(chosen)}", "'" + chosen + "'")
            .replace("${q(current)}", "'Boros Energy'")
            .replace('"metalytics".', "")
            .replace("LIMIT 30", "")
        )
        got = {r[0] for r in built_all.execute(sql).fetchall()}
        want = {
            f["card_name"]
            for f in field
            if f["card_key"] in by_key
            and ref.card_fits(
                by_key[f["card_key"]]["cast_colors"], by_key[f["card_key"]]["hybrid_colors"], chosen
            )
        }
        assert got == want, chosen
