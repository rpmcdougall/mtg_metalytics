"""Runtime configuration, read from environment variables (and a local .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

# Repo root = two levels above src/mtg_metalytics/
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = PROJECT_ROOT / "models"
SEEDS_DIR = PROJECT_ROOT / "seeds"

TOPDECK_URL = "https://topdeck.gg/api/v2/tournaments"
GAME = "Magic: The Gathering"
FORMAT = "Modern"

# Model variable defaults live in dbt_project.yml (`vars:`), the single source of truth (D24).
DBT_PROJECT_FILE = PROJECT_ROOT / "dbt_project.yml"
DEFAULT_VARS: dict[str, float | int | str] = dict(
    yaml.safe_load(DBT_PROJECT_FILE.read_text()).get("vars") or {}
)


@dataclass(frozen=True)
class Settings:
    topdeck_api_key: str | None
    motherduck_token: str | None
    motherduck_database: str
    local_db_path: Path
    decklistcache_dir: Path
    vars: dict[str, float | int] = field(default_factory=lambda: dict(DEFAULT_VARS))

    @property
    def uses_motherduck(self) -> bool:
        return bool(self.motherduck_token)


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings(
        topdeck_api_key=os.getenv("TOPDECK_API_KEY") or None,
        motherduck_token=os.getenv("MOTHERDUCK_TOKEN") or None,
        motherduck_database=os.getenv("MOTHERDUCK_DATABASE", "metalytics"),
        local_db_path=Path(
            os.getenv("METALYTICS_DB_PATH", PROJECT_ROOT / "data/metalytics.duckdb")
        ),
        # sparse clone of the community decklist cache (git-ignored, under data/)
        decklistcache_dir=Path(os.getenv("DECKLISTCACHE_DIR", PROJECT_ROOT / "data/decklistcache")),
    )
