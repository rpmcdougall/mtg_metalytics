"""Runtime configuration, read from environment variables (and a local .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Repo root = two levels above src/mtg_metalytics/
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = PROJECT_ROOT / "models"
SEEDS_DIR = PROJECT_ROOT / "seeds"

TOPDECK_URL = "https://topdeck.gg/api/v2/tournaments"
GAME = "Magic: The Gathering"
FORMAT = "Modern"

# Model variables, referenced in SQL as {{ var('name', default) }}.
# Defaults live here so the CLI, tests and SQL agree. Override with `--var key=value`.
DEFAULT_VARS: dict[str, float | int] = {
    "min_matches": 10,  # matchups with fewer matches are treated as 50%
    "top_n": 6,  # size of the "top decks" field for ev_top6
    "replicator_rounds": 3,  # iterations of replicator dynamics for projected share
    # lookbacks, anchored on the latest tournament (D20): the field is what people play now;
    # matchups change slowly and rare decks need games, so they get a longer window
    "field_window_days": 60,
    "history_window_days": 365,  # monthly shares / peak detection for "faded" decks (D21)
    "min_month_decks": 100,  # a month needs this many public decks to count for peaks (D21)
    # sleeper labels (D21; owner-approved thresholds)
    "rare_max_share": 0.03,
    "faded_peak_min": 0.05,
    "faded_now_max": 0.02,
    "rising_max_share": 0.05,
    "rising_min_growth": 1.5,
    "rising_recent_days": 28,
    "post_ban_field": 1,  # 1 = drop archetypes killed by seeds/banlist.csv from the field (D20)
    "matchup_window_days": 180,
    "sleeper_min_ev": 0.52,  # ev_top6 threshold for the is_sleeper flag
    "sleeper_min_coverage": 0.5,  # min share of the top-N field backed by real data
    "sleeper_min_lb": 0.5,  # is_sleeper also needs ev_top6's lower bound above this (D18)
    "confidence_z": 1.96,  # z for ev_top6_lb / ev_top6_ub (1.96 ~ 95%)
    # matchup shrinkage toward 50% (D22): -1 = empirical Bayes, 0 = off, > 0 = fixed pseudo-matches
    "shrinkage_k": -1,
    "shrinkage_k_fallback": 40,
    "include_leagues": 0,  # 1 = count MTGO League (5-0 only) decks in meta share / field
    "field_platform": "paper",  # field for share/top-N/EV: paper | mtgo | all (D17)
    "field_event_cap": 128,  # an event counts for at most this many decks in field shares (D19)
    "field_week_cap": 300,  # a week counts for at most this many (event-capped) decks (D19)
}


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
