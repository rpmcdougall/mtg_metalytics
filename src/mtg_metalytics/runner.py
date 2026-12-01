"""Tiny dbt-shaped SQL runner.

Conventions (kept dbt-compatible so a dbt project can adopt models/ and seeds/ later):
  * models/<schema>/[<subdir>/]<name>.sql is a single SELECT, materialised as <schema>.<name>
    (<schema> is the top-level folder; subfolders such as staging/topdeck/ only organise files).
  * {{ ref('name') }}            -> <schema>.<name> of another model or seed
  * {{ source('raw', 'table') }} -> raw.table
  * {{ var('name', default) }}   -> value from runtime vars (config.DEFAULT_VARS + overrides)
  * seeds/<name>.csv             -> table seeds.<name>
Dependencies are discovered from ref() calls and executed in topological order.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from pathlib import Path

import duckdb

from mtg_metalytics.config import MODELS_DIR, SEEDS_DIR

log = logging.getLogger(__name__)

_Q = r"""['"]([^'"]+)['"]"""
REF_RE = re.compile(r"\{\{\s*ref\(\s*" + _Q + r"\s*\)\s*\}\}")
SOURCE_RE = re.compile(r"\{\{\s*source\(\s*" + _Q + r"\s*,\s*" + _Q + r"\s*\)\s*\}\}")
VAR_RE = re.compile(r"\{\{\s*var\(\s*" + _Q + r"\s*(?:,\s*([^)]+?))?\s*\)\s*\}\}")


@dataclass
class Node:
    name: str
    schema: str
    path: Path
    kind: str  # "model" | "seed"
    sql: str = ""
    deps: set[str] = field(default_factory=set)

    @property
    def relation(self) -> str:
        return f"{self.schema}.{self.name}"


def discover(models_dir: Path = MODELS_DIR, seeds_dir: Path = SEEDS_DIR) -> dict[str, Node]:
    nodes: dict[str, Node] = {}
    for csv in sorted(seeds_dir.glob("*.csv")):
        nodes[csv.stem] = Node(csv.stem, "seeds", csv, "seed")
    for path in sorted(models_dir.rglob("*.sql")):
        if path.stem in nodes:
            raise ValueError(f"Duplicate model name: {path.stem}")
        sql = path.read_text()
        # schema = top-level folder under models/ (so models/staging/<source>/x.sql -> staging.x)
        schema = path.relative_to(models_dir).parts[0]
        node = Node(path.stem, schema, path, "model", sql, set(REF_RE.findall(sql)))
        nodes[path.stem] = node
    for node in nodes.values():
        missing = node.deps - nodes.keys()
        if missing:
            raise ValueError(f"{node.path}: unknown ref(s) {sorted(missing)}")
    return nodes


def render(sql: str, nodes: dict[str, Node], variables: dict[str, object]) -> str:
    def _var(m: re.Match) -> str:
        name, default = m.group(1), m.group(2)
        if name in variables:
            return str(variables[name])
        if default is None:
            raise KeyError(f"var('{name}') has no value and no default")
        return default.strip().strip("'\"")

    sql = REF_RE.sub(lambda m: nodes[m.group(1)].relation, sql)
    sql = SOURCE_RE.sub(lambda m: f"{m.group(1)}.{m.group(2)}", sql)
    return VAR_RE.sub(_var, sql)


def execution_order(nodes: dict[str, Node], select: list[str] | None = None) -> list[str]:
    order = list(TopologicalSorter({n: node.deps for n, node in nodes.items()}).static_order())
    if select:
        unknown = set(select) - nodes.keys()
        if unknown:
            raise ValueError(f"Unknown model(s): {sorted(unknown)}")
        order = [n for n in order if n in select]
    return order


def run(
    con: duckdb.DuckDBPyConnection,
    variables: dict[str, object],
    select: list[str] | None = None,
    models_dir: Path = MODELS_DIR,
    seeds_dir: Path = SEEDS_DIR,
) -> list[str]:
    """Build seeds + models. Returns the relations built, in order."""
    nodes = discover(models_dir, seeds_dir)
    built = []
    for name in execution_order(nodes, select):
        node = nodes[name]
        con.execute(f"create schema if not exists {node.schema}")
        if node.kind == "seed":
            con.execute(
                f"create or replace table {node.relation} as "
                "select * from read_csv(?, header = true, auto_detect = true)",
                [str(node.path)],
            )
        else:
            body = render(node.sql, nodes, variables).rstrip().rstrip(";")
            try:
                con.execute(f"create or replace table {node.relation} as\n{body}")
            except duckdb.Error as e:
                raise RuntimeError(f"Model {node.path} failed: {e}") from e
        log.info("built %s", node.relation)
        built.append(node.relation)
    return built
