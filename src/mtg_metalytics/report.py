"""Pretty-print marts for the terminal (and phone-sized SSH sessions)."""

from __future__ import annotations

import duckdb
from rich.console import Console
from rich.table import Table

ATTRIBUTION = (
    "Data provided by TopDeck.gg (https://topdeck.gg); Melee.gg & MTGO via MTGODecklistCache"
)

SLEEPER_SQL = """
select archetype, decks, share, ev_proj_top6, ev_top6, ev_top6_lb, ev_top6_ub, projected_share,
       coverage_top6, is_top_n, sleeper_label, banned_card_pct, peak_share, peak_month,
       share_growth, name_status
from marts.sleeper_score
where archetype <> 'Unknown'
-- sleepers first (faded, rising, rare: D21); archetypes with no matchup data last (their assumed
-- 50% has no variance, so its lower bound would otherwise outrank real data); then by lower
-- bound vs the top N (D18)
order by
    case sleeper_label
        when 'faded & positioned' then 0 when 'rising' then 1 when 'rare & strong' then 2
        else 3
    end,
    coalesce(coverage_top6, 0) = 0,
    ev_top6_lb desc nulls last
limit ?
"""


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def band(x: float | None, lo: float | None, hi: float | None) -> str:
    """'56.0% (53.1-58.9)': point estimate with its confidence band (D18)."""
    if x is None:
        return "-"
    if lo is None or hi is None or hi - lo < 1e-9:
        return pct(x)
    return f"{100 * x:.1f}% ({100 * lo:.1f}-{100 * hi:.1f})"


def sleeper_table(con: duckdb.DuckDBPyConnection, limit: int = 25) -> Table:
    rows = con.execute(SLEEPER_SQL, [limit]).fetchall()
    table = Table(
        title=f"Modern sleeper report (field: {_field(con)}{_excluded(con)})",
        caption=f"{LIKELY_NOTE}\n{ATTRIBUTION}",
    )
    for col, justify in [
        ("Archetype", "left"),
        ("Decks", "right"),
        ("Share", "right"),
        ("EV top-N (95% CI)", "right"),
        ("EV proj.", "right"),
        ("Proj. share", "right"),
        ("Coverage", "right"),
        ("", "left"),
    ]:
        table.add_column(col, justify=justify)
    for arch, decks, share, evp, ev6, lb, ub, proj, cov, top_n, lab, ban, pk, pkm, gr, ns in rows:
        tag = _tag(top_n, lab, ban, pk, pkm, gr)
        table.add_row(
            _name(arch, ns),
            str(decks),
            pct(share),
            band(ev6, lb, ub),
            pct(evp),
            pct(proj),
            pct(cov),
            tag,
        )
    return table


LIKELY_NOTE = "? = likely archetype name, not yet confirmed (D25)"


def _name(archetype: str, name_status: str | None) -> str:
    """'Oculus Ritual?' when the name is inferred and unconfirmed (D25)."""
    return f"{archetype}?" if name_status == "likely" else archetype


# flag archetypes whose pre-ban results may flatter them (D20)
BANNED_CAVEAT_MIN = 0.25


def _label(label, peak, peak_month, growth) -> str:
    """'FADED (peak 18% Jun)' / 'RISING (x2.4)' / 'RARE & STRONG' (D21)."""
    if label == "faded & positioned":
        when = peak_month.strftime("%b") if peak_month else "?"
        return f"FADED (peak {100 * (peak or 0):.0f}% {when})"
    if label == "rising":
        return f"RISING (x{growth:.1f})" if growth else "RISING (new)"
    return label.upper() if label else ""


def _tag(top_n, label, banned_pct, peak=None, peak_month=None, growth=None, bold=False) -> str:
    text = _label(label, peak, peak_month, growth)
    tag = (f"**{text}**" if bold else text) if label else ("top-N" if top_n else "")
    if banned_pct is not None and banned_pct >= BANNED_CAVEAT_MIN:
        tag = (tag + " " if tag else "") + f"⚠ {100 * banned_pct:.0f}% ran a banned card"
    return tag


def _excluded(con: duckdb.DuckDBPyConnection) -> str:
    """Archetypes removed from the field by the banlist, if the post-ban field is on (D20)."""
    on = con.execute("select bool_or(post_ban_field) from marts.sleeper_score").fetchone()[0]
    if not on:
        return ""
    dead = [
        r[0]
        for r in con.execute(
            "select archetype from intermediate.int_archetype_status where is_dead order by 1"
        ).fetchall()
    ]
    return f"; post-ban, excludes {', '.join(dead)}" if dead else ""


def _field(con: duckdb.DuckDBPyConnection) -> str:
    """Which platform the sleeper field was computed on (D17)."""
    row = con.execute("select any_value(field_platform) from marts.sleeper_score").fetchone()
    return row[0] if row and row[0] else "?"


def sleeper_markdown(con: duckdb.DuckDBPyConnection, limit: int = 25) -> str:
    """GitHub-flavoured markdown version (used for the Actions job summary)."""
    rows = con.execute(SLEEPER_SQL, [limit]).fetchall()
    lines = [
        f"**Modern sleeper report** (field: {_field(con)}{_excluded(con)}; "
        "matchups pooled across platforms)",
        "",
        "| Archetype | Decks | Share | EV top-N (95% CI) | EV proj. | Proj. share | Coverage | |",
        "|---|--:|--:|--:|--:|--:|--:|---|",
    ]
    for arch, decks, share, evp, ev6, lb, ub, proj, cov, top_n, lab, ban, pk, pkm, gr, ns in rows:
        tag = _tag(top_n, lab, ban, pk, pkm, gr, bold=True)
        lines.append(
            f"| {_name(arch, ns)} | {decks} | {pct(share)} | {band(ev6, lb, ub)} | {pct(evp)} "
            f"| {pct(proj)} | {pct(cov)} | {tag} |"
        )
    lines.append(f"\n_{LIKELY_NOTE}_")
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
