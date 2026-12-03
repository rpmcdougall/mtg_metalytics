"""Deploy MotherDuck Dives kept as code in dives/<name>/ (Phase 4, D23).

Python port of MotherDuck's blessed-dives-example `scripts/deploy-dive.sh`:
  * dives/<name>/<name>.tsx is the component; dives/<name>/dive_metadata.json has title,
    description and requiredResources ([{url, alias}], e.g. md:metalytics).
  * the local-preview `export const REQUIRED_DATABASES ...` line is stripped (the runtime
    declares it; a duplicate breaks the Dive), so keep it on ONE line.
  * create with MD_CREATE_DIVE, or update with MD_UPDATE_DIVE_CONTENT + MD_UPDATE_DIVE_METADATA,
    matching an existing Dive by exact title (0 -> create, 1 -> update, >1 -> error).
Dives live only in MotherDuck, so this needs MOTHERDUCK_TOKEN. Dives are private to the token's
owner unless shared; we never share them (D13/D15).
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from mtg_metalytics.config import PROJECT_ROOT

DIVES_DIR = PROJECT_ROOT / "dives"
REQUIRED_DATABASES_RE = re.compile(r"^export const REQUIRED_DATABASES[^\n]*\n", re.MULTILINE)


@dataclass(frozen=True)
class Dive:
    name: str
    title: str
    description: str
    required_resources: list[dict]
    source: str

    @property
    def content(self) -> str:
        """Component source as deployed: the local-only REQUIRED_DATABASES line removed."""
        return REQUIRED_DATABASES_RE.sub("", self.source)


def discover(dives_dir: Path = DIVES_DIR) -> list[Dive]:
    out = []
    for folder in sorted(p for p in dives_dir.iterdir() if p.is_dir()):
        meta = json.loads((folder / "dive_metadata.json").read_text())
        resources = meta.get("requiredResources") or []
        if not resources:
            raise ValueError(f"{folder.name}: dive_metadata.json must declare requiredResources")
        out.append(
            Dive(
                name=folder.name,
                title=meta["title"],
                description=meta.get("description", ""),
                required_resources=resources,
                source=(folder / f"{folder.name}.tsx").read_text(),
            )
        )
    return out


def sql_str(value: str) -> str:
    """SQL string literal (quotes doubled)."""
    return "'" + str(value).replace("'", "''") + "'"


def resources_sql(resources: list[dict]) -> str:
    """[{'url': 'md:metalytics', 'alias': 'metalytics'}] as a DuckDB struct-list literal."""
    items = [f"{{'url': {sql_str(r['url'])}, 'alias': {sql_str(r['alias'])}}}" for r in resources]
    return "[" + ", ".join(items) + "]"


def deploy_title(dive: Dive, preview_branch: str | None) -> str:
    return f"{dive.title}:{preview_branch} (Preview)" if preview_branch else dive.title


def plan_statements(
    dive: Dive, content_path: Path, existing_ids: list[str], title: str
) -> list[str]:
    """SQL to create or update one Dive. Content is read with read_text() from a temp file, as
    the official script does, so the component source is never spliced into SQL text."""
    load = (
        f"SET VARIABLE dive_content = (SELECT content FROM read_text({sql_str(str(content_path))}))"
    )
    common = (
        "content = getvariable('dive_content'), api_version = 1,"
        f" required_resources = {resources_sql(dive.required_resources)}"
    )
    if not existing_ids:
        return [
            load,
            f"SELECT id FROM MD_CREATE_DIVE(title = {sql_str(title)}, {common},"
            f" description = {sql_str(dive.description)})",
        ]
    if len(existing_ids) == 1:
        dive_id = sql_str(existing_ids[0])
        return [
            load,
            f"FROM MD_UPDATE_DIVE_CONTENT(id = {dive_id}::UUID, {common})",
            f"FROM MD_UPDATE_DIVE_METADATA(id = {dive_id}::UUID, title = {sql_str(title)},"
            f" description = {sql_str(dive.description)})",
        ]
    raise ValueError(f"Found {len(existing_ids)} Dives titled {title!r}; expected 0 or 1")


def deploy(con, dive: Dive, preview_branch: str | None = None, dry_run: bool = False) -> dict:
    """Create or update one Dive. Returns {'title', 'action', 'id', 'url', 'sql'}.
    With con=None (dry run without MotherDuck) the existing-Dive lookup is skipped and the
    plan assumes a create."""
    title = deploy_title(dive, preview_branch)
    if con is None and not dry_run:
        raise ValueError("deploying needs a MotherDuck connection")
    existing = (
        []
        if con is None
        else [
            str(r[0])
            for r in con.execute(
                "SELECT id FROM MD_LIST_DIVES() WHERE title = ?", [title]
            ).fetchall()
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        content_path = Path(tmp) / f"{dive.name}.tsx"
        content_path.write_text(dive.content)
        statements = plan_statements(dive, content_path, existing, title)
        action = "create" if not existing else "update"
        dive_id = existing[0] if existing else None
        if not dry_run:
            result = None
            for stmt in statements:
                result = con.execute(stmt)
            if action == "create":
                dive_id = str(result.fetchone()[0])
    url = f"https://app.motherduck.com/dives/{dive_id}" if dive_id else None
    return {"title": title, "action": action, "id": dive_id, "url": url, "sql": statements}
