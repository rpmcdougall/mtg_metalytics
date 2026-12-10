"""`metalytics` CLI: ingest | reports | load-fixture | build | check | report | inspect-raw."""

from __future__ import annotations

import json
import logging
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from mtg_metalytics import (
    build,
    checks,
    db,
    decklistcache,
    dives,
    ingest,
    report,
    reports,
    scryfall,
    shape,
)
from mtg_metalytics.config import DEFAULT_VARS, load_settings

app = typer.Typer(
    help="Modern metagame pipeline. Data provided by TopDeck.gg.", no_args_is_help=True
)


def _parse_vars(pairs: list[str] | None) -> dict[str, object]:
    out: dict[str, object] = dict(DEFAULT_VARS)
    for pair in pairs or []:
        key, _, value = pair.partition("=")
        if not value:
            raise typer.BadParameter(f"--var expects key=value, got {pair!r}")
        out[key.strip()] = _coerce(value.strip())
    return out


def _coerce(value: str) -> object:
    """'1' -> 1, '0.03' -> 0.03, 'paper' -> 'paper' (dbt --vars keep their types)."""
    for cast in (int, float):
        try:
            return cast(value)
        except ValueError:
            pass
    return value


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO, format="%(levelname)s %(message)s"
    )


class Source(StrEnum):
    all = "all"
    topdeck = "topdeck"
    decklistcache = "decklistcache"


@app.command("ingest")
def ingest_cmd(
    days: Annotated[
        int | None,
        typer.Option(help="Fetch the last N days. Default: incremental from latest landed event."),
    ] = None,
    source: Annotated[Source, typer.Option(help="Which source to ingest")] = Source.all,
) -> None:
    """Pull Modern tournaments into raw (TopDeck.gg API and/or the MTGODecklistCache repo).

    With --source all, each source runs independently: a failure in one is reported and the
    command exits 1 at the end, but the other source still lands.
    """
    settings = load_settings()
    con = db.connect(settings)
    failures: list[str] = []

    if source in (Source.all, Source.topdeck):
        if not settings.topdeck_api_key:
            msg = "TOPDECK_API_KEY is not set (see .env.example)"
            if source is Source.topdeck:
                raise typer.BadParameter(msg)
            typer.echo(f"skipping topdeck: {msg}")
        else:
            try:
                client = ingest.TopDeckClient(settings.topdeck_api_key)
                n = ingest.run_ingest(con, client, days)
                typer.echo(f"topdeck: landed {n} tournaments into raw.tournaments")
            except Exception as e:  # noqa: BLE001 - keep going with the other source
                failures.append(f"topdeck: {e}")

    if source in (Source.all, Source.decklistcache):
        try:
            n = decklistcache.run(con, settings.decklistcache_dir, days)
            typer.echo(f"decklistcache: landed {n} Modern tournaments into raw.cache_tournaments")
        except Exception as e:  # noqa: BLE001
            failures.append(f"decklistcache: {e}")

    for f in failures:
        typer.echo(f"FAILED {f}", err=True)
    if failures:
        raise typer.Exit(code=1)


@app.command("load-fixture")
def load_fixture_cmd(path: str) -> None:
    """Land offline data: a TopDeck JSON file, or a directory laid out like the decklist cache."""
    con = db.connect(load_settings())
    if Path(path).is_dir():
        files = list(decklistcache.iter_files(Path(path), date.min, date.max))
        n = decklistcache.land(con, files)
        typer.echo(f"Landed {n} Modern cache tournaments from {path}")
    else:
        typer.echo(f"Landed {ingest.load_fixture(con, path)} tournaments from {path}")


@app.command("reports")
def reports_cmd() -> None:
    """Fetch external meta reports (Karol's weekly MTGO breakdown, D29) into raw.ext_*.

    Polite: honours robots.txt, conditional GET, >= 3 s between requests. Only numbers are
    stored; an unchanged post is skipped.
    """
    con = db.connect(load_settings())
    landed, unchanged = reports.run(con)
    typer.echo(f"reports: landed {landed} new or changed reports, {unchanged} unchanged")


@app.command("refresh-card-colors")
def refresh_card_colors_cmd(
    out: Annotated[str, typer.Option(help="Seed file to write")] = "seeds/card_colors.csv",
) -> None:
    """Download Scryfall's card data and rewrite the card colour seed (D27). Commit the result."""
    n = scryfall.write_seed(scryfall.iter_rows(scryfall.download_lines()), Path(out))
    typer.echo(f"wrote {n} Modern cards to {out}")


@app.command("build")
def build_cmd(
    select: Annotated[list[str] | None, typer.Option(help="Only build these models")] = None,
    var: Annotated[list[str] | None, typer.Option(help="Override a model var: key=value")] = None,
) -> None:
    """Seed and run the dbt models (staging -> intermediate -> marts), D24."""
    settings = load_settings()
    con = db.connect(settings)  # creates raw schemas / MotherDuck database before dbt runs
    target = "motherduck" if settings.uses_motherduck else "local"
    built = build.build(_parse_vars(var), select, target=target, db_path=settings.local_db_path)
    for rel in built:
        rows = con.execute(f"select count(*) from {rel}").fetchone()[0]
        typer.echo(f"built {rel:<40} {rows:>8} rows")


@app.command("check")
def check_cmd() -> None:
    """Data-quality checks on the built tables. Exits 1 if any ERROR check fails."""
    con = db.connect(load_settings())
    results = checks.run_checks(con)
    typer.echo(checks.format_results(results))
    unmapped = checks.unmapped_report_decks(con)
    if unmapped:
        typer.echo("report decks to add to seeds/deck_alias.csv: " + ", ".join(unmapped))
    if checks.has_errors(results):
        raise typer.Exit(code=1)


@app.command("inspect-raw")
def inspect_raw_cmd(
    limit: Annotated[int, typer.Option(help="Most recent N tournaments to describe")] = 50,
    source: Annotated[Source, typer.Option(help="Which source's payloads")] = Source.all,
) -> None:
    """Print the redacted shape of landed payloads (paths, types, counts; no personal data)."""
    con = db.connect(load_settings())
    queries = {
        Source.topdeck: "select payload from raw.tournaments"
        " order by start_date desc nulls last limit ?",
        Source.decklistcache: "select payload from raw.cache_tournaments"
        " order by event_date desc nulls last limit ?",
    }
    for src, sql in queries.items():
        if source in (Source.all, src):
            rows = con.execute(sql, [limit]).fetchall()
            typer.echo(f"== {src.value}")
            typer.echo(shape.describe(json.loads(r[0]) for r in rows))


@app.command("deploy-dives")
def deploy_dives_cmd(
    dive: Annotated[list[str] | None, typer.Option(help="Only these dive folders")] = None,
    preview_branch: Annotated[
        str | None, typer.Option(help="Deploy as '<title>:<branch> (Preview)'")
    ] = None,
    dry_run: Annotated[bool, typer.Option(help="Print the SQL, change nothing")] = False,
) -> None:
    """Create or update the MotherDuck Dives in dives/ (needs MOTHERDUCK_TOKEN)."""
    settings = load_settings()
    if not settings.uses_motherduck and not dry_run:
        raise typer.BadParameter(
            "Dives live in MotherDuck: set MOTHERDUCK_TOKEN (or use --dry-run)"
        )
    found = dives.discover()
    if dive:
        unknown = set(dive) - {d.name for d in found}
        if unknown:
            raise typer.BadParameter(f"Unknown dive folder(s): {sorted(unknown)}")
        found = [d for d in found if d.name in dive]
    con = db.connect(settings) if settings.uses_motherduck else None
    for d in found:
        result = dives.deploy(con, d, preview_branch=preview_branch, dry_run=dry_run)
        if dry_run:
            checked = "" if con is not None else " (existing Dives not checked: no MotherDuck)"
            typer.echo(f"[dry run] would {result['action']} {result['title']!r}{checked}")
            for stmt in result["sql"]:
                typer.echo(f"  {stmt[:160]}{'...' if len(stmt) > 160 else ''}")
        else:
            typer.echo(f"{result['action']}d {result['title']!r}: {result['url']}")


@app.command("report")
def report_cmd(
    limit: Annotated[int, typer.Option(help="Rows to show")] = 25,
    markdown: Annotated[bool, typer.Option(help="Emit a markdown table instead")] = False,
) -> None:
    """Print the sleeper table."""
    report.print_report(db.connect(load_settings()), limit, markdown)


if __name__ == "__main__":
    app()
