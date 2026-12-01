"""`metalytics` CLI: ingest | load-fixture | build | check | report | inspect-raw."""

from __future__ import annotations

import json
import logging
from typing import Annotated

import typer

from mtg_metalytics import checks, db, ingest, report, runner, shape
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
        out[key.strip()] = value.strip()
    return out


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO, format="%(levelname)s %(message)s"
    )


@app.command("ingest")
def ingest_cmd(
    days: Annotated[
        int | None,
        typer.Option(help="Fetch the last N days. Default: incremental from latest landed event."),
    ] = None,
) -> None:
    """Pull Modern tournaments from TopDeck.gg into raw.tournaments."""
    settings = load_settings()
    if not settings.topdeck_api_key:
        raise typer.BadParameter("TOPDECK_API_KEY is not set (see .env.example)")
    con = db.connect(settings)
    client = ingest.TopDeckClient(settings.topdeck_api_key)
    n = ingest.run_ingest(con, client, days)
    typer.echo(f"Landed {n} tournaments into raw.tournaments")


@app.command("load-fixture")
def load_fixture_cmd(path: str) -> None:
    """Land a saved API response JSON file (offline dev)."""
    con = db.connect(load_settings())
    typer.echo(f"Landed {ingest.load_fixture(con, path)} tournaments from {path}")


@app.command("build")
def build_cmd(
    select: Annotated[list[str] | None, typer.Option(help="Only build these models")] = None,
    var: Annotated[list[str] | None, typer.Option(help="Override a model var: key=value")] = None,
) -> None:
    """Load seeds and run all SQL models (staging -> intermediate -> marts)."""
    con = db.connect(load_settings())
    for rel in runner.run(con, _parse_vars(var), select):
        rows = con.execute(f"select count(*) from {rel}").fetchone()[0]
        typer.echo(f"built {rel:<40} {rows:>8} rows")


@app.command("check")
def check_cmd() -> None:
    """Data-quality checks on the built tables. Exits 1 if any ERROR check fails."""
    results = checks.run_checks(db.connect(load_settings()))
    typer.echo(checks.format_results(results))
    if checks.has_errors(results):
        raise typer.Exit(code=1)


@app.command("inspect-raw")
def inspect_raw_cmd(
    limit: Annotated[int, typer.Option(help="Most recent N tournaments to describe")] = 50,
) -> None:
    """Print the redacted shape of landed payloads (paths, types, counts; no personal data)."""
    con = db.connect(load_settings())
    rows = con.execute(
        "select payload from raw.tournaments order by start_date desc nulls last limit ?",
        [limit],
    ).fetchall()
    typer.echo(shape.describe(json.loads(r[0]) for r in rows))


@app.command("report")
def report_cmd(
    limit: Annotated[int, typer.Option(help="Rows to show")] = 25,
    markdown: Annotated[bool, typer.Option(help="Emit a markdown table instead")] = False,
) -> None:
    """Print the sleeper table."""
    report.print_report(db.connect(load_settings()), limit, markdown)


if __name__ == "__main__":
    app()
