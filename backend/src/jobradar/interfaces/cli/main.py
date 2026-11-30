"""`jobradar` command line (thin: parse → application service → print).

Shell access to the host is the owner's credential, so CLI calls run as Actor(kind=cli).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from alembic import command
from alembic.config import Config

from jobradar.application.actor import Actor
from jobradar.application.dto import RunView
from jobradar.application.errors import AppError
from jobradar.application.probe import write_report
from jobradar.bootstrap import Services, services
from jobradar.config.settings import get_settings
from jobradar.infrastructure.sources.fixtures import load_fixture_payloads
from jobradar.infrastructure.sources.registry import all_adapters
from jobradar.observability.logging import configure_logging

app = typer.Typer(help="JobRadar: self-hosted job discovery.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
sources_app = typer.Typer(help="Job sources.", no_args_is_help=True)
companies_app = typer.Typer(help="Company catalog.", no_args_is_help=True)
runs_app = typer.Typer(help="Discovery runs.", no_args_is_help=True)
jobs_app = typer.Typer(help="Jobs.", no_args_is_help=True)
app.add_typer(db_app, name="db")
app.add_typer(sources_app, name="sources")
app.add_typer(companies_app, name="companies")
app.add_typer(runs_app, name="runs")
app.add_typer(jobs_app, name="jobs")

ACTOR = Actor.cli()


@app.callback()
def _setup() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)


def _ready() -> Services:
    """Services with the source table synced to the code (needs a migrated database)."""
    svc = services()
    svc.sources.sync_registry()
    return svc


def _fail(exc: AppError) -> None:
    typer.secho(f"Error ({exc.code}): {exc}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=2)


# ---------------------------------------------------------------- db


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Apply database migrations, then sync the source registry."""
    ini = Path(__file__).resolve().parents[4] / "alembic.ini"
    cfg = Config(str(ini))
    cfg.attributes["database_url"] = get_settings().database_url.get_secret_value()
    command.upgrade(cfg, "head")
    services().sources.sync_registry()
    typer.echo("Database is at the latest migration; sources synced.")


# ---------------------------------------------------------------- sources


@sources_app.command("list")
def sources_list() -> None:
    for s in _ready().sources.list_sources():
        probe = {None: "never", True: "pass", False: "FAIL"}[s.last_probe_ok]
        typer.echo(
            f"{s.key:<11} {'on ' if s.enabled else 'off'}  {s.feasibility:<9} "
            f"health={s.health:<8} probe={probe:<5} last_success={_dt(s.last_success_at)}"
        )


@sources_app.command("enable")
def sources_enable(key: str) -> None:
    try:
        _ready().sources.set_enabled(ACTOR, key, True)
    except AppError as exc:
        _fail(exc)
    typer.echo(f"{key} enabled.")


@sources_app.command("disable")
def sources_disable(key: str) -> None:
    try:
        _ready().sources.set_enabled(ACTOR, key, False)
    except AppError as exc:
        _fail(exc)
    typer.echo(f"{key} disabled.")


# ---------------------------------------------------------------- companies


@companies_app.command("add")
def companies_add(
    name: str,
    ats: Annotated[str | None, typer.Option(help="greenhouse, ashby or lever")] = None,
    board: Annotated[str | None, typer.Option(help="Board token, e.g. 'stripe'")] = None,
    careers_url: Annotated[str | None, typer.Option(help="Careers URL on a supported ATS")] = None,
    domain: Annotated[str | None, typer.Option()] = None,
    status: Annotated[str, typer.Option()] = "approved",
) -> None:
    """Add a company (and optionally its ATS board). Verify boards with `jobradar probe`."""
    try:
        view = services().catalog.add_company(
            ACTOR,
            name,
            ats=ats,
            board_token=board,
            careers_url=careers_url,
            domain=domain,
            status=status,
        )
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{view.name} [{view.status}] id={view.id}")
    for b in view.boards:
        typer.echo(f"  {b.ats}:{b.board_token} {b.verification_status}")


@companies_app.command("list")
def companies_list(status: Annotated[str | None, typer.Option()] = None) -> None:
    for c in services().catalog.list_companies(status):
        boards = ", ".join(f"{b.ats}:{b.board_token}({b.verification_status})" for b in c.boards)
        typer.echo(f"{c.name:<30} {c.status:<9} {boards}")


@companies_app.command("verify")
def companies_verify(out: Annotated[Path, typer.Option()] = Path("probe-reports")) -> None:
    """Probe every catalog board live and mark it verified or failed."""
    svc = _ready()
    boards = [f"{b.ats}:{b.board_token}" for c in svc.catalog.list_companies() for b in c.boards]
    if not boards:
        typer.echo("No boards in the catalog.")
        return
    ats = sorted({b.split(":")[0] for b in boards})
    results = svc.probe.probe(ACTOR, sources=ats, boards=boards)
    for r in results:
        typer.echo(f"{r.target:<30} {'PASS' if r.ok else 'FAIL'} jobs={r.jobs} {r.error or ''}")
    typer.echo(f"Report: {write_report(results, out)}")


# ---------------------------------------------------------------- probe


@app.command("probe")
def probe(
    source: Annotated[list[str] | None, typer.Option(help="Source key; repeatable")] = None,
    board: Annotated[list[str] | None, typer.Option(help="ats:token; repeatable")] = None,
    out: Annotated[Path, typer.Option()] = Path("probe-reports"),
) -> None:
    """Live probe: real requests, real counts, timestamped report."""
    try:
        results = _ready().probe.probe(ACTOR, sources=source, boards=board or [])
    except AppError as exc:
        _fail(exc)
        return
    for r in results:
        typer.echo(
            f"{r.target:<30} {'PASS' if r.ok else 'FAIL'} {r.duration_ms:>6} ms "
            f"jobs={r.jobs:<5} rejected={r.rejected:<3} {r.error or ''}"
        )
    typer.echo(f"Report: {write_report(results, out)}")


# ---------------------------------------------------------------- runs


@app.command("run")
def run(
    source: Annotated[list[str] | None, typer.Option(help="Limit to these sources")] = None,
    fixtures: Annotated[
        Path | None, typer.Option(help="Use recorded fixtures from this folder (labelled FIXTURE)")
    ] = None,
) -> None:
    """Run discovery now."""
    svc = _ready()
    try:
        run_id = svc.runs.start_run(ACTOR, "cli", sources=source, is_fixture=fixtures is not None)
        loader = None
        if fixtures is not None:
            adapters = all_adapters()

            def loader(key: str) -> list:  # type: ignore[type-arg]
                return load_fixture_payloads(fixtures, adapters[key])

        view = svc.runs.execute(run_id, fixture_loader=loader)
    except AppError as exc:
        _fail(exc)
        return
    _print_run(view)


@runs_app.command("list")
def runs_list(limit: int = 20) -> None:
    for r in services().runs.list_runs(limit):
        label = " FIXTURE" if r.is_fixture else ""
        typer.echo(
            f"{r.id}  {r.status:<10} {_dt(r.created_at)}  "
            f"retained={r.totals.get('retained', '-')}{label}"
        )


@runs_app.command("show")
def runs_show(run_id: str) -> None:
    try:
        _print_run(services().runs.get_run(run_id))
    except AppError as exc:
        _fail(exc)


@runs_app.command("cancel")
def runs_cancel(run_id: str) -> None:
    try:
        services().runs.request_cancel(ACTOR, run_id)
    except AppError as exc:
        _fail(exc)
    typer.echo("Cancellation requested.")


@jobs_app.command("list")
def jobs_list(
    limit: int = 30,
    include_fixtures: Annotated[bool, typer.Option("--include-fixtures")] = False,
) -> None:
    for j in services().runs.list_jobs(limit, include_fixtures=include_fixtures):
        label = "FIXTURE " if j.is_fixture else ""
        typer.echo(
            f"{label}{j.company[:24]:<24} {j.title[:50]:<50} {j.remote_type:<7} "
            f"{','.join(j.sources)}"
        )


def _print_run(view: RunView) -> None:
    label = "  [FIXTURE RUN: recorded data, not live]" if view.is_fixture else ""
    typer.echo(f"Run {view.id}: {view.status.upper()}{label}")
    typer.echo(f"Totals: {view.totals}")
    if view.error_summary:
        typer.echo(f"Errors: {view.error_summary}")
    typer.echo("Sources:")
    for s in view.sources:
        extra = s.skip_reason or s.error_detail or ""
        typer.echo(
            f"  {s.source_key:<11} {s.status:<9} fetched={s.fetched} normalized={s.normalized} "
            f"rejected={s.rejected} dedup={s.deduplicated} retained={s.retained} "
            f"{s.duration_ms} ms {extra}"
        )
    typer.echo("Stages:")
    for stage, status, _counts in view.stages:
        typer.echo(f"  {stage:<12} {status}")


def _dt(value: object) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if hasattr(value, "strftime") else "-"


if __name__ == "__main__":
    app()
