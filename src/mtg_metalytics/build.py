"""Run the dbt Core project in-process (D24): used by `metalytics build` and by the test suite.

* One parse per process: the manifest is cached and reused, so each later invocation takes
  ~0.3 s. Runtime `--vars` are still honoured with a cached manifest (verified), and the profile
  (and so METALYTICS_DB_PATH) is re-read on every invocation.
* Seeds and models can be selected together: seeds go through `dbt seed`, models through
  `dbt run` (no dbt tests here; those run in `dbt build` in CI and daily-ingest).
* dbt-duckdb opens the same DuckDB file in-process, so a caller's open connection to that file
  keeps working and sees the results.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from dbt.cli.main import dbtRunner

from mtg_metalytics.config import DEFAULT_VARS, PROJECT_ROOT

SEEDS_DIR = PROJECT_ROOT / "seeds"
_BASE_ARGS = ["--profiles-dir", str(PROJECT_ROOT), "--project-dir", str(PROJECT_ROOT)]
_runner: dbtRunner | None = None


def seed_names() -> set[str]:
    return {p.stem for p in SEEDS_DIR.glob("*.csv")}


def _get_runner() -> dbtRunner:
    global _runner
    if _runner is None:
        res = dbtRunner().invoke(["parse", "--quiet", *_BASE_ARGS])
        if not res.success:
            raise RuntimeError(f"dbt parse failed: {res.exception}")
        _runner = dbtRunner(manifest=res.result)
    return _runner


def reset() -> None:
    """Forget the cached manifest (call after changing model or seed files in-process)."""
    global _runner
    _runner = None


def _invoke(command: str, select: list[str] | None, variables: dict, target: str) -> list[str]:
    args = [command, "--quiet", "--target", target, "--vars", json.dumps(variables), *_BASE_ARGS]
    if select:
        args += ["--select", *select]
    res = _get_runner().invoke(args)
    results = list(res.result or []) if res.result is not None else []
    failed = [r for r in results if str(r.status) not in ("success", "pass")]
    if not res.success or failed:
        detail = "; ".join(f"{r.node.name}: {r.message}" for r in failed) or str(res.exception)
        raise RuntimeError(f"dbt {command} failed: {detail}")
    return [f"{r.node.schema}.{r.node.name}" for r in results]


def build(
    variables: dict | None = None,
    select: list[str] | None = None,
    target: str = "local",
    db_path: Path | str | None = None,
) -> list[str]:
    """Seed + run (all, or the selected seeds/models). Returns the relations built, in order.
    db_path sets METALYTICS_DB_PATH for the `local` target."""
    if db_path is not None:
        os.environ["METALYTICS_DB_PATH"] = str(db_path)
    variables = {**DEFAULT_VARS, **(variables or {})}
    seeds = seed_names()
    built: list[str] = []
    if select is None:
        built += _invoke("seed", None, variables, target)
        built += _invoke("run", None, variables, target)
        return built
    sel_seeds = [s for s in select if s in seeds]
    sel_models = [s for s in select if s not in seeds]
    if sel_seeds:
        built += _invoke("seed", sel_seeds, variables, target)
    if sel_models:
        built += _invoke("run", sel_models, variables, target)
    return built
