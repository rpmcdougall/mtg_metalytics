"""Pretty-print marts for the terminal (and phone-sized SSH sessions)."""

from __future__ import annotations

import duckdb
from rich.console import Console
from rich.table import Table

ATTRIBUTION = (
    "Data provided by TopDeck.gg (https://topdeck.gg); Melee.gg & MTGO via MTGODecklistCache"
)

SLEEPER_SQL = """
select archetype, decks, share, ev_field, ev_top6, projected_share, coverage_top6, is_top_n,
       is_sleeper
from marts.sleeper_score
where archetype <> 'Unknown'
order by is_sleeper desc, ev_top6 desc
limit ?
"""


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def sleeper_table(con: duckdb.DuckDBPyConnection, limit: int = 25) -> Table:
    rows = con.execute(SLEEPER_SQL, [limit]).fetchall()
    table = Table(title=f"Modern sleeper report (field: {_field(con)})", caption=ATTRIBUTION)
    for col, justify in [
        ("Archetype", "left"),
        ("Decks", "right"),
        ("Share", "right"),
        ("EV field", "right"),
        ("EV top-N", "right"),
        ("Proj. share", "right"),
        ("Coverage", "right"),
        ("", "left"),
    ]:
        table.add_column(col, justify=justify)
    for arch, decks, share, ev, ev6, proj, cov, top_n, sleeper in rows:
        tag = "SLEEPER" if sleeper else ("top-N" if top_n else "")
        table.add_row(arch, str(decks), pct(share), pct(ev), pct(ev6), pct(proj), pct(cov), tag)
    return table


def _field(con: duckdb.DuckDBPyConnection) -> str:
    """Which platform the sleeper field was computed on (D17)."""
    row = con.execute("select any_value(field_platform) from marts.sleeper_score").fetchone()
    return row[0] if row and row[0] else "?"


def sleeper_markdown(con: duckdb.DuckDBPyConnection, limit: int = 25) -> str:
    """GitHub-flavoured markdown version (used for the Actions job summary)."""
    rows = con.execute(SLEEPER_SQL, [limit]).fetchall()
    lines = [
        f"**Modern sleeper report** (field: {_field(con)}; matchups pooled across platforms)",
        "",
        "| Archetype | Decks | Share | EV field | EV top-N | Proj. share | Coverage | |",
        "|---|--:|--:|--:|--:|--:|--:|---|",
    ]
    for arch, decks, share, ev, ev6, proj, cov, top_n, sleeper in rows:
        tag = "**SLEEPER**" if sleeper else ("top-N" if top_n else "")
        lines.append(
            f"| {arch} | {decks} | {pct(share)} | {pct(ev)} | {pct(ev6)} | {pct(proj)} "
            f"| {pct(cov)} | {tag} |"
        )
    lines.append(
        "\n_[Data provided by TopDeck.gg](https://topdeck.gg); Melee.gg & MTGO via "
        "[MTGODecklistCache](https://github.com/Jiliac/MTGODecklistCache)_"
    )
    return "\n".join(lines)


def print_report(con: duckdb.DuckDBPyConnection, limit: int = 25, markdown: bool = False) -> None:
    if markdown:
        print(sleeper_markdown(con, limit))
    else:
        Console().print(sleeper_table(con, limit))
