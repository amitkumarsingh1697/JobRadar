"""`jobradar` command line (thin: parse → application service → print).

Shell access to the host is the owner's credential, so CLI calls run as Actor(kind=cli).
"""

from __future__ import annotations

import csv
import dataclasses
import io
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any

import structlog
import typer
from alembic import command
from alembic.config import Config

from jobradar.application import resume_assist
from jobradar.application.actor import Actor
from jobradar.application.dto import RunView
from jobradar.application.errors import AppError, NotFoundError, ValidationFailedError
from jobradar.application.exports import ExportFilters
from jobradar.application.probe import write_report
from jobradar.application.resumes import ResumeView
from jobradar.application.upgrade_checks import FAIL, PASS
from jobradar.bootstrap import Services, services
from jobradar.config.brand import brand_from
from jobradar.config.settings import Mode, get_settings
from jobradar.config.validation import ConfigIssue, check_settings, errors
from jobradar.domain import resume as resume_domain
from jobradar.domain import taxonomy as role_taxonomy
from jobradar.infrastructure.llm.client import OllamaClient
from jobradar.infrastructure.resume import reader as resume_reader
from jobradar.infrastructure.sources.fixtures import load_fixture_payloads
from jobradar.infrastructure.sources.registry import all_adapters
from jobradar.observability.logging import configure_logging

app = typer.Typer(help="JobRadar: self-hosted job discovery.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
sources_app = typer.Typer(help="Job sources.", no_args_is_help=True)
companies_app = typer.Typer(help="Company catalog.", no_args_is_help=True)
runs_app = typer.Typer(help="Discovery runs.", no_args_is_help=True)
jobs_app = typer.Typer(help="Jobs.", no_args_is_help=True)
prefs_app = typer.Typer(help="Preferences (versioned).", no_args_is_help=True)
apps_app = typer.Typer(help="Application tracker.", no_args_is_help=True)
intake_app = typer.Typer(help="Add a job by hand.", no_args_is_help=True)
discover_app = typer.Typer(
    help="Company discovery: find, verify and score companies for your review.",
    no_args_is_help=True,
)
app.add_typer(db_app, name="db")
app.add_typer(sources_app, name="sources")
app.add_typer(companies_app, name="companies")
app.add_typer(runs_app, name="runs")
app.add_typer(jobs_app, name="jobs")
app.add_typer(prefs_app, name="prefs")
app.add_typer(apps_app, name="applications")
app.add_typer(intake_app, name="intake")
app.add_typer(discover_app, name="discover")
config_app = typer.Typer(help="Configuration.", no_args_is_help=True)
app.add_typer(config_app, name="config")
profile_app = typer.Typer(
    help="Your claim profile: the only facts resumes and cover letters may state.",
    no_args_is_help=True,
)
materials_app = typer.Typer(help="Tailored resumes and cover letters.", no_args_is_help=True)
app.add_typer(profile_app, name="profile")
app.add_typer(materials_app, name="materials")

ACTOR = Actor.cli()


@app.callback()
def _setup() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    if settings.log_json:  # deployed logs say which edition and environment wrote them
        structlog.contextvars.bind_contextvars(mode=settings.mode.value, env=settings.env.value)


def _ready() -> Services:
    """Services with the source table synced to the code (needs a migrated database)."""
    svc = services()
    svc.sources.sync_registry()
    return svc


def _fail(exc: AppError) -> None:
    typer.secho(f"Error ({exc.code}): {exc}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=2)


# ---------------------------------------------------------------- config


def _print_issues(issues: list[ConfigIssue]) -> None:
    for issue in issues:
        colour = typer.colors.RED if issue.level == "error" else typer.colors.YELLOW
        label = "ERROR" if issue.level == "error" else "WARN "
        typer.secho(f"{label} {issue.env_var}: {issue.message}", fg=colour, err=True)


@config_app.command("check")
def config_check() -> None:
    """Check the configuration (mode, environment, required settings). Exits 1 on errors."""
    settings = get_settings()
    issues = check_settings(settings)
    typer.echo(f"Mode {settings.mode.value}, environment {settings.env.value}.")
    _print_issues(issues)
    if errors(issues):
        raise typer.Exit(code=1)
    typer.echo("Configuration is valid." + (" (with warnings)" if issues else ""))


# ---------------------------------------------------------------- db


# The first v2 revision. Upgrading an existing database past it needs a fresh, verified
# backup (DATABASE_MIGRATIONS §1.6, TC-MIG-06).
FIRST_V2_REVISION = "0011"


def _alembic_config() -> Config:
    ini = Path(__file__).resolve().parents[4] / "alembic.ini"
    cfg = Config(str(ini))
    cfg.attributes["database_url"] = get_settings().database_url.get_secret_value()
    return cfg


def pending_revisions(cfg: Config) -> tuple[str | None, list[str]]:
    """The database's current revision and the revisions ``upgrade head`` would apply."""
    from alembic.runtime.migration import MigrationContext  # noqa: PLC0415
    from alembic.script import ScriptDirectory  # noqa: PLC0415
    from sqlalchemy import create_engine  # noqa: PLC0415

    script = ScriptDirectory.from_config(cfg)
    engine = create_engine(cfg.attributes["database_url"])
    try:
        with engine.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
    finally:
        engine.dispose()
    pending = [r.revision for r in script.iterate_revisions("head", current)]
    return current, sorted(pending)


@db_app.command("upgrade")
def db_upgrade(
    i_have_a_backup: Annotated[
        bool,
        typer.Option(
            "--i-have-a-backup",
            help="Skip the backup check (you took and checked a backup another way).",
        ),
    ] = False,
) -> None:
    """Apply database migrations, then sync the source registry.

    An existing database is only taken past the first v2 migration when a backup taken in
    the last 24 hours has been verified (`jobradar backup create` then `backup verify`).
    """
    cfg = _alembic_config()
    current, pending = pending_revisions(cfg)
    if current is not None and any(r >= FIRST_V2_REVISION for r in pending) and not i_have_a_backup:
        fresh = services().backups.fresh_verified()
        if fresh is None:
            typer.secho(
                f"Not upgrading: migrations {', '.join(pending)} change the database layout "
                "and need a backup from the last 24 hours that has been verified.\n"
                "Run `uv run jobradar backup create` and `uv run jobradar backup verify`, "
                "then try again.",
                fg=typer.colors.RED,
                err=True,
            )
            raise typer.Exit(code=1)
        typer.echo(f"Verified backup {fresh.name} found; upgrading {current} -> {pending[-1]}.")
    command.upgrade(cfg, "head")
    services().sources.sync_registry()
    written = services().compensation.backfill()
    if written:
        typer.echo(f"Read the pay of {written} jobs into job_compensation.")
    placed = services().geo.backfill()
    if placed:
        typer.echo(f"Read the locations and remote scope of {placed} jobs.")
    synced = services().taxonomy.sync()
    if synced:
        typer.echo(f"Updated {synced} role taxonomy rows.")
    classified = services().taxonomy.backfill()
    if classified:
        typer.echo(f"Read the role families and skills of {classified} jobs.")
    imported = services().career.backfill_from_preferences()
    if imported:
        typer.echo(f"Put {imported} skills from your preferences on your career profile.")
    months = services().career.backfill_experience_from_preferences()
    if months is not None:
        typer.echo(
            f"Put {months / 12:g} years of experience from your preferences on your profile."
        )
    families = services().roles.backfill_from_preferences()
    if families:
        typer.echo(f"Approved {families} role families from your role targets.")
    split = services().search_prefs.backfill_from_preferences()
    if split.search:
        typer.echo(
            f"Copied your search settings, {split.locations} locations and "
            f"{split.employers} employer choices out of your preferences."
        )
    typer.echo("Database is at the latest migration; sources synced.")


@db_app.command("verify-v2")
def db_verify_v2() -> None:
    """Check that the v2 upgrade lost nothing (DATABASE_MIGRATIONS §6). Read-only.

    Compares row counts with the newest backup taken before the upgrade, and checks
    ownership, the Telegram link and the owner's sign-in.
    """
    checks = services().upgrade_checks.run()
    for check in checks:
        colour = {PASS: typer.colors.GREEN, FAIL: typer.colors.RED}.get(check.result)
        typer.secho(f"{check.name:<17} {check.result:<19} {check.detail}", fg=colour)
    if any(c.result == FAIL for c in checks):
        raise typer.Exit(code=1)
    typer.echo("Upgrade verified.")


@db_app.command("shadow-compare")
def db_shadow_compare(
    record: Annotated[
        bool, typer.Option(help="Append the result to data/shadow/compare.jsonl")
    ] = False,
    history: Annotated[bool, typer.Option(help="Show the recorded daily comparisons")] = False,
) -> None:
    """Compare the v1 and v2 open-job sets (M2.5c). Read-only unless --record.

    The server records one comparison a day; Gate 2 needs a week with no disagreement.
    """
    svc = services().shadow
    if history:
        rows = svc.history()
        if not rows:
            typer.echo("No comparisons recorded yet.")
        for row in rows:
            typer.echo(f"{row['at'][:16]}  jobs={row['jobs']:<6} open={row['both_open']:<6} "
                       f"disagreements={row['disagreements']}")  # fmt: skip
        return
    report = svc.compare(record=record)
    typer.echo(f"Jobs {report.jobs}: open in both {report.both_open}, closed in both "
               f"{report.both_closed}, open only in v1 {report.open_only_in_v1}, "
               f"open only in v2 {report.open_only_in_v2}")  # fmt: skip
    for pair, n in sorted(report.pairs.items(), key=lambda p: -p[1]):
        mark = "  ≠" if pair in report.samples else "   "
        typer.echo(f"{mark} {pair:<45} {n}")
    for pair, ids in report.samples.items():
        typer.echo(f"Examples of {pair}: {', '.join(ids)}")
    if report.disagreements:
        raise typer.Exit(code=1)
    typer.echo("The v1 and v2 open-job sets agree.")


# ---------------------------------------------------------------- sources


@sources_app.command("list")
def sources_list() -> None:
    for s in _ready().sources.list_sources():
        probe = {None: "never", True: "pass", False: "FAIL"}[s.last_probe_ok]
        typer.echo(
            f"{s.key:<11} {'on ' if s.enabled else 'off'}  {s.feasibility:<9} "
            f"health={s.health:<8} probe={probe:<5} last_success={_dt(s.last_success_at)} "
            f"permission={s.permission_status}"
        )


@sources_app.command("review")
def sources_review(
    key: str,
    decision: Annotated[str, typer.Option(help="CANONICAL §4 permission value")],
    note: Annotated[str, typer.Option(help="Why: this is the compliance record")],
    evidence: Annotated[list[str] | None, typer.Option(help="https:// link (repeatable)")] = None,
) -> None:
    """Record a permission decision for a provider (SOURCE_GOVERNANCE §3)."""
    try:
        view = _ready().sources.record_review(ACTOR, key, decision, note, evidence)
    except AppError as exc:
        _fail(exc)
    typer.echo(f"{key}: permission {view.permission_status}.")


@sources_app.command("reviews")
def sources_reviews(key: str) -> None:
    """Permission decisions recorded for a provider, newest first."""
    for r in _ready().sources.reviews(key):
        typer.echo(f"{_dt(r.reviewed_at)}  {r.decision:<22} until {_dt(r.expires_at)}  {r.notes}")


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
    ats: Annotated[str | None, typer.Option(help="greenhouse, ashby, lever or workable")] = None,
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


registry_app = typer.Typer(
    help="Open company registry (Wikidata, CC0, free): refresh, import, stats.",
    no_args_is_help=True,
)
companies_app.add_typer(registry_app, name="registry")


@registry_app.command("refresh")
def registry_refresh(
    query: Annotated[
        list[str] | None, typer.Option(help="Only these query bands; repeatable")
    ] = None,
) -> None:
    """Fetch companies from the Wikidata Query Service, store them, link your companies."""
    try:
        result = _ready().directory.refresh(ACTOR, query)
    except AppError as exc:
        _fail(exc)
        return
    for name, info in result.pop("queries", {}).items():
        typer.echo(f"  {name:<22} {info}")
    typer.echo(json.dumps(result, indent=2, default=str))


@registry_app.command("import")
def registry_import(path: Path) -> None:
    """Import a saved Wikidata Query Service JSON response (or a JSON list of them)."""
    if path.stat().st_size > 200 * 1024 * 1024:
        _fail(ValidationFailedError("file is larger than 200 MB"))
        return
    try:
        result = _ready().directory.import_file(ACTOR, path.read_text(encoding="utf-8"))
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(json.dumps(result, indent=2, default=str))


@registry_app.command("recognize")
def registry_recognize(
    relink: Annotated[bool, typer.Option(help="Check already linked companies too")] = False,
) -> None:
    """Link your companies to registry entries (adds tier and official website)."""
    typer.echo(json.dumps(_ready().directory.recognize(ACTOR, relink=relink), indent=2))


@registry_app.command("stats")
def registry_stats() -> None:
    stats = _ready().directory.stats()
    typer.echo(json.dumps(dataclasses.asdict(stats), indent=2, default=str))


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
    if not view.is_fixture:
        svc.notifications.run_finished(view.id)  # sent by the server's Telegram bot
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


@runs_app.command("report")
def runs_report(
    run_id: str,
    top: int = 25,
    out: Annotated[Path | None, typer.Option(help="Write the Markdown report here")] = None,
) -> None:
    """Run report: eligibility counts, rejection reasons and the top jobs by Priority."""
    try:
        text = services().exports.run_report(run_id, top=top)
    except AppError as exc:
        _fail(exc)
        return
    if out is None:
        typer.echo(text)
    else:
        _write_private(out, text.encode())
        typer.echo(f"Report written to {out}")


# ---------------------------------------------------------------- jobs


@jobs_app.command("list")
def jobs_list(
    limit: int = 30,
    include_fixtures: Annotated[bool, typer.Option("--include-fixtures")] = False,
    eligibility: Annotated[
        list[str] | None,
        typer.Option(help="eligible, uncertain, rejected; repeatable (default: not rejected)"),
    ] = None,
    sort: Annotated[str, typer.Option(help="recent or priority")] = "priority",
) -> None:
    try:
        rows = services().runs.list_jobs(
            limit,
            include_fixtures=include_fixtures,
            eligibility=eligibility or ["eligible", "uncertain"],
            sort=sort,
        )
    except AppError as exc:
        _fail(exc)
        return
    for j in rows:
        label = "FIXTURE " if j.is_fixture else ""
        pri = "  -" if j.priority is None else f"{j.priority:3.0f}"
        typer.echo(
            f"{pri} {j.eligibility:<9} {label}{j.company[:22]:<22} {j.title[:48]:<48} "
            f"{j.remote_type:<7} {j.id}"
        )


@jobs_app.command("contacts")
def jobs_contacts(
    limit: int = 200,
    include_ineligible: Annotated[bool, typer.Option("--include-ineligible")] = False,
    csv_out: Annotated[
        Path | None, typer.Option("--csv", help="Also write a CSV (mode 600)")
    ] = None,
) -> None:
    """Your jobs whose posting publishes an application email (nothing is sent)."""
    rows = services().contacts.jobs_with_contacts(
        include_ineligible=include_ineligible, limit=limit
    )
    if not rows:
        typer.echo("No shown job publishes an application email yet.")
    for r in rows:
        emails = ", ".join(c.email for c in r.contacts)
        typer.echo(
            f"{r.rank_score:5.1f} {r.band:<7} {r.company[:22]:<22} {r.title[:44]:<44} {emails}"
        )
    if csv_out is not None:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["score", "band", "eligibility", "company", "title", "emails", "url", "job_id"])
        for r in rows:
            w.writerow([r.rank_score, r.band, r.eligibility, r.company, r.title,
                        " ".join(c.email for c in r.contacts), r.url, r.job_id])  # fmt: skip
        _write_private(csv_out, buf.getvalue().encode())
        typer.echo(f"{len(rows)} jobs written to {csv_out} (contact data: do not commit it).")


@jobs_app.command("explain")
def jobs_explain(job_id: str) -> None:
    """Why a job is eligible, uncertain or rejected, and how it was scored."""
    try:
        e = services().evaluation.explain(job_id)
        match = services().matching.explain(uuid.UUID(job_id))
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{e.title} — {e.company}")
    if match is not None:
        typer.echo(
            f"Match score: {match['rank_score']:.0f} ({match['band']}), "
            f"{match['eligibility'].replace('_', ' ')}"
        )
        for r in match["reasons"]:
            typer.echo(f"  {r['tone']}: {r['text']}")
        typer.echo("")
        typer.echo("Older rules (kept for reference; lists use the match score above):")
    for note in e.notes:
        typer.secho(f"! {note}", fg=typer.colors.YELLOW)
    typer.echo(f"Eligibility: {e.eligibility.upper()}")
    for r in e.reasons:
        typer.echo(f"  rejected: {r}")
    for u in e.uncertainties:
        typer.echo(f"  uncertain: {u}")
    for f in e.flags:
        typer.echo(f"  flag: {f}")
    tier = e.location_tier or "unknown"
    typer.echo(f"India eligibility: {e.india_eligibility} | location tier: {tier}")
    for ev in e.india_evidence:
        typer.echo(f'  evidence ({ev.get("source")}): "{ev.get("quote")}"')
    exp = e.experience
    if exp["min"] is not None:
        typer.echo(f'Experience asked: {exp["min"]:g}+ years: "{exp["evidence"]}"')
    fit = "unknown" if e.fitness is None else f"{e.fitness:.0f}"
    typer.echo(f"Fitness: {fit} (coverage {e.fitness_coverage:.0%})")
    for c in e.fitness_components:
        score = "unknown" if c["score"] is None else f"{c['score']:.0f}"
        typer.echo(f"  {c['name']:<11} {score:>7}  w={c['weight']:.2f}  {'; '.join(c['evidence'])}")
    typer.echo(f"Priority: {e.priority:.0f}")
    for name, part in e.priority_parts.items():
        typer.echo(f"  {name:<12} {part['score']:>5.0f}  w={part['weight']:.2f}  {part['why']}")
    typer.echo(f"Confidence: {e.confidence} ({e.confidence_value:.2f})")
    if e.confidence_missing:
        typer.echo(f"  missing: {', '.join(e.confidence_missing)}")
    if e.gaps:
        typer.echo("Gaps: " + "; ".join(e.gaps[:10]))
    typer.echo(f"Verification: {e.verification_state}")
    typer.echo(f"Scored with preferences r{e.prefs_revision}, scoring {e.scoring_version}")


@jobs_app.command("status")
def jobs_status(
    job_id: str,
    status: str,
    note: Annotated[str | None, typer.Option()] = None,
    follow_up: Annotated[
        datetime | None, typer.Option(help="ISO time with offset, e.g. 2026-12-05T10:00+05:30")
    ] = None,
) -> None:
    """Record a tracker status (JobRadar never applies for you)."""
    try:
        change = services().tracker.set_status(
            ACTOR, job_id, status, note=note, follow_up_at=follow_up
        )
    except AppError as exc:
        _fail(exc)
        return
    a = change.application
    typer.echo(f"{a.title} — {a.company}: {a.status}" + ("" if change.changed else " (unchanged)"))


@jobs_app.command("reevaluate")
def jobs_reevaluate() -> None:
    """Evaluate every open job again with the current preferences."""
    counts = services().evaluation.reevaluate_open(ACTOR)
    typer.echo(f"Re-evaluated: {counts}")


# ---------------------------------------------------------------- applications


@apps_app.command("list")
def applications_list(status: Annotated[str | None, typer.Option()] = None) -> None:
    try:
        rows = services().tracker.list(status)
    except AppError as exc:
        _fail(exc)
        return
    for a in rows:
        follow = f" follow-up {_dt(a.follow_up_at)}" if a.follow_up_at else ""
        typer.echo(
            f"{a.status:<13} {_dt(a.status_changed_at)} {a.company[:22]:<22} {a.title[:50]}{follow}"
        )


@apps_app.command("show")
def applications_show(job_id: str) -> None:
    try:
        a = services().tracker.get(job_id)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{a.title} — {a.company}: {a.status}")
    if a.apply_url:
        typer.echo(f"Apply: {a.apply_url}")
    for h in a.history:
        typer.echo(
            f"  {_dt(h.at)} {h.from_status or '-'} → {h.to_status} ({h.actor})"
            + (f": {h.note}" if h.note else "")
        )


# ---------------------------------------------------------------- preferences


@prefs_app.command("show")
def prefs_show() -> None:
    """Summary of the current revision (compensation and profile values are hidden)."""
    view = services().preferences.current()
    p = view.prefs
    typer.echo(f"Revision {view.revision} ({view.note or ''})")
    typer.echo(f"Target families: {', '.join(p.roles.families)}")
    typer.echo(
        f"Experience: target {p.experience.target_years:g}, bounds "
        f"{p.experience.lower_bound:g}–{p.experience.upper_bound:g}"
    )
    typer.echo(
        f"Freshness: prefer ≤{p.freshness.prefer_hours} h, flag >{p.freshness.flag_days} d, "
        f"exclude >{p.freshness.exclude_days} d"
    )
    typer.echo(f"Priority weights: {p.priority_weights.model_dump()}")
    typer.echo(f"Fitness weights: {p.fitness_weights.model_dump()}")
    typer.echo(
        f"Profile: {len(p.profile.skills)} skills, {len(p.profile.domains)} domains "
        f"(values hidden); FX rates: {', '.join(p.compensation.fx) or 'none'}"
    )
    typer.echo(
        "Use `jobradar prefs export --out FILE` for the full file (it holds personal values)."
    )


@prefs_app.command("export")
def prefs_export(out: Annotated[Path, typer.Option(help="File to write (mode 600)")]) -> None:
    _write_private(out, services().preferences.export_yaml().encode())
    typer.echo(f"Preferences written to {out} (owner-only permissions). Do not commit it.")


@prefs_app.command("import")
def prefs_import(
    file: Path,
    replace: Annotated[bool, typer.Option("--replace", help="Replace instead of merge")] = False,
) -> None:
    """Import a YAML file. By default it is merged onto the current revision."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        typer.secho(f"Cannot read {file}: {exc.strerror}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    try:
        view = services().preferences.import_yaml(ACTOR, text, merge=not replace)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Stored preferences revision {view.revision}; open jobs re-evaluated.")


@prefs_app.command("set")
def prefs_set(path: str, value: str) -> None:
    """Set one value, e.g. `jobradar prefs set freshness.flag_days 21`."""
    try:
        view = services().preferences.set_value(ACTOR, path, value)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Stored preferences revision {view.revision}; open jobs re-evaluated.")


@prefs_app.command("history")
def prefs_history(limit: int = 20) -> None:
    for v in services().preferences.history(limit):
        typer.echo(f"r{v.revision:<4} {_dt(v.created_at)} {v.created_by or '':<9} {v.note or ''}")


@prefs_app.command("where")
def prefs_where() -> None:
    """Where you search: locations, search settings, followed and excluded employers."""
    prefs = services().search_prefs.all()
    if not prefs["locations"]:
        typer.echo("No locations yet: `jobradar prefs location IN --city Noida`.")
    for p in prefs["locations"]:
        place = f"{p['city']}, {p['country_code']}" if p["city"] else p["country_code"]
        state = "" if p["enabled"] else " (off)"
        typer.echo(f"P{p['priority']} {place:<28} {'/'.join(p['arrangements'])}{state}")
    search = prefs["search"]
    if search:
        floor = "set" if search["salary_floor_amount"] is not None else "none"
        kinds = ", ".join(search["employment_types"])
        typer.echo(
            f"Remote: {search['remote_mode']}; salary floor: {floor} "
            f"({search['salary_floor_component']}); types: {kinds}; "
            f"min relevance {search['min_relevance']}; "
            f"jobs up to {search['freshness_max_days']} days old"
        )
    for e in prefs["employers"]:
        typer.echo(f"{e['preference']:<8} {e['name']}")


@prefs_app.command("location")
def prefs_location(
    country: Annotated[str, typer.Argument(help="Two-letter country code, e.g. IN")],
    city: Annotated[str | None, typer.Option(help="Leave out for the whole country")] = None,
    priority: Annotated[int, typer.Option(min=1, max=3)] = 1,
    arrangements: Annotated[
        str, typer.Option(help="remote,hybrid,onsite")
    ] = "remote,hybrid,onsite",
    remove: Annotated[bool, typer.Option("--remove", help="Remove this place")] = False,
) -> None:
    """Add, change or remove one preferred location."""
    svc = services().search_prefs
    keep = [{k: v for k, v in p.items() if k != "id"} for p in svc.all()["locations"]]
    key = (country.upper(), (city or "").casefold())
    keep = [p for p in keep if (p["country_code"], (p["city"] or "").casefold()) != key]
    if not remove:
        kinds = [a.strip() for a in arrangements.split(",") if a.strip()]
        keep.append(
            {"country_code": country, "city": city, "priority": priority, "arrangements": kinds}
        )
    try:
        rows = svc.put_locations(ACTOR, keep)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{len(rows)} preferred locations.")


@prefs_app.command("search")
def prefs_search(
    field: str,
    value: Annotated[str, typer.Argument(help='JSON, e.g. 60, true, "remote_only", ["full_time"]')],
) -> None:
    """Change one search setting, e.g. `jobradar prefs search min_relevance 60`."""
    try:
        parsed = json.loads(value)
    except ValueError:
        parsed = value  # a bare word such as remote_only
    try:
        services().search_prefs.patch_search(ACTOR, {field: parsed})
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Updated {field}.")


@prefs_app.command("employer")
def prefs_employer(
    employer: Annotated[str, typer.Argument(help="Employer name or id")],
    choice: Annotated[str, typer.Argument(help="follow, exclude or clear")],
) -> None:
    """Follow or exclude an employer for your own search, or clear the choice."""
    svc = services().search_prefs
    try:
        eid = svc.employer_id_for(employer)
        if choice == "clear":
            svc.clear_employer(ACTOR, eid)
        else:
            svc.set_employer(ACTOR, eid, choice)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{employer}: {choice}.")


# ---------------------------------------------------------------- export


@app.command("export")
def export(
    fmt: Annotated[str, typer.Option("--format", help="xlsx or csv")] = "xlsx",
    run_id: Annotated[str | None, typer.Option("--run")] = None,
    eligibility: Annotated[list[str] | None, typer.Option(help="repeatable")] = None,
    min_priority: Annotated[float | None, typer.Option()] = None,
    include_fixtures: Annotated[bool, typer.Option("--include-fixtures")] = False,
    limit: int = 1000,
) -> None:
    """Export ranked jobs (default: eligible and uncertain) to the data directory."""
    filters = ExportFilters(
        eligibility=tuple(eligibility) if eligibility else ("eligible", "uncertain"),
        run_id=run_id,
        min_priority=min_priority,
        include_fixtures=include_fixtures,
        limit=limit,
    )
    try:
        result = services().exports.export(ACTOR, fmt, filters)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{result.rows} jobs → {result.path} (sha256 {result.sha256[:16]}…)")


# ---------------------------------------------------------------- intake


@intake_app.command("url")
def intake_url(
    url: str, company: Annotated[str | None, typer.Option(help="Company name if unclear")] = None
) -> None:
    """Add one job page. Restricted sites (LinkedIn, Naukri, ...) are refused: paste text."""
    try:
        r = _ready().intake.from_url(ACTOR, url, company=company)
    except AppError as exc:
        _fail(exc)
        return
    _print_intake(r)


@intake_app.command("text")
def intake_text(
    title: Annotated[str, typer.Option()],
    company: Annotated[str, typer.Option()],
    file: Annotated[Path | None, typer.Option(help="Text file; omit to read stdin")] = None,
    url: Annotated[str | None, typer.Option()] = None,
    location: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Add a job from pasted posting text."""
    try:
        text = file.read_text(encoding="utf-8") if file else sys.stdin.read()
    except OSError as exc:
        typer.secho(f"Cannot read {file}: {exc.strerror}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    try:
        r = _ready().intake.from_text(
            ACTOR, title=title, company=company, text=text, url=url, location=location
        )
    except AppError as exc:
        _fail(exc)
        return
    _print_intake(r)


def _print_intake(r: object) -> None:
    typer.echo(
        f"Job {getattr(r, 'job_id', '')} {'added' if getattr(r, 'is_new', False) else 'updated'} "
        f"via {getattr(r, 'method', '')}: {getattr(r, 'eligibility', '')}"
    )
    for w in getattr(r, "warnings", []):
        typer.secho(f"! {w}", fg=typer.colors.YELLOW)


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    path.chmod(0o600)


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
            f"rejected={s.rejected} already_known={s.deduplicated} kept={s.retained} "
            f"{s.duration_ms} ms {extra}"
        )
    typer.echo("Stages:")
    for stage, status, counts in view.stages:
        detail = counts.get("reason") or counts.get("note") or ""
        if stage in ("eligibility", "verify", "export") and status == "succeeded":
            detail = ", ".join(f"{k}={v}" for k, v in counts.items())
        typer.echo(f"  {stage:<12} {status:<9} {detail}")
    typer.echo(f"Report: jobradar runs report {view.id}")


def _dt(value: object) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if hasattr(value, "strftime") else "-"


if __name__ == "__main__":
    app()


# ---------------------------------------------------------------- discover


@discover_app.command("run")
def discover_run(
    no_websites: Annotated[bool, typer.Option("--no-websites", help="Skip website checks")] = False,
    no_wikidata: Annotated[bool, typer.Option("--no-wikidata", help="Skip Wikidata")] = False,
    max_probes: Annotated[int | None, typer.Option(help="ATS probe budget (0-2000)")] = None,
    no_lookup: Annotated[
        bool, typer.Option("--no-lookup", help="Skip the ATS board lookup by company name")
    ] = False,
) -> None:
    """Run company discovery now. Nothing is approved automatically."""
    try:
        run = _ready().discovery.run(
            ACTOR,
            websites=False if no_websites else None,
            wikidata=False if no_wikidata else None,
            max_probes=max_probes,
            board_lookup=not no_lookup,
        )
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Discovery run {run.id}: {run.status.upper()}")
    for stage, status, counts, error in run.stages:
        if stage == "complete":
            continue
        shown = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        typer.echo(f"  {stage:<9} {status:<9} {shown}")
        if error:
            typer.secho(f"            error: {error}", fg=typer.colors.YELLOW)
    counts = _ready().discovery.counts_by_status()
    typer.echo("Companies by status: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


@discover_app.command("list")
def discover_list(
    status: Annotated[str, typer.Option(help="suggested, discovered_low, approved, ...")] = (
        "suggested"
    ),
    limit: Annotated[int, typer.Option(min=1, max=500)] = 30,
) -> None:
    """The review queue (default) or any other status, by relevance."""
    try:
        items = services().discovery.list_companies(status, limit)
    except AppError as exc:
        _fail(exc)
        return
    if not items:
        typer.echo(f"No companies with status {status}.")
        return
    for c in items:
        rel = f"{c.relevance:5.1f}" if c.relevance is not None else "  -  "
        cov = f"{c.coverage:.0%}" if c.coverage is not None else "-"
        star = "*" if c.highlighted else " "
        verified = "✓" if c.website_verified in ("high", "medium") else " "
        typer.echo(
            f"{star}{rel} cov {cov:>4} {c.confidence or '-':<6} {c.name[:28]:<28} "
            f"{(c.domain or '-')[:24]:<24}{verified} {c.india_evidence:<27} "
            f"roles {c.matching_vacancies or 0}/{c.active_vacancies or 0:<4} "
            f"{c.ats_status:<29} {c.company_type or '-'}{' STAFFING' if c.is_staffing else ''}"
            f"  id={c.id}"
        )


@discover_app.command("show")
def discover_show(company_id: str) -> None:
    """Everything known about one company, with sources and evidence."""
    try:
        d = services().discovery.show(company_id)
    except AppError as exc:
        _fail(exc)
        return
    c = d.company
    typer.echo(f"{c.name} [{c.status}] id={c.id}")
    typer.echo(
        f"  relevance {c.relevance} (coverage {c.coverage}, confidence {c.confidence}); "
        f"India evidence {c.india_evidence}; ATS {c.ats_status}; type {c.company_type or '-'}"
    )
    typer.echo(
        f"  website {c.domain or '-'} verified={c.website_verified or 'no'}; "
        f"HQ {d.hq_country or '-'}; Wikidata {d.wikidata_qid or '-'}"
    )
    if d.parent:
        typer.echo(f"  parent: {d.parent[1]} ({d.parent[0]})")
    for sid, name in d.subsidiaries:
        typer.echo(f"  subsidiary: {name} ({sid})")
    for name, role, conf, verified in d.domains:
        typer.echo(f"  domain {name} ({role}, {conf}{', verified' if verified else ''})")
    for b in d.boards:
        typer.echo(
            f"  board {b.ats}:{b.board_token} {b.verification_status} "
            f"jobs={b.last_job_count} {b.last_error or ''}"
        )
    for f in d.facts:
        quote = f' "{f.quote}"' if f.quote else ""
        typer.echo(f"  fact {f.field}={f.value} [{f.source_key}, {f.confidence}]{quote}")
    if d.score_parts:
        typer.echo("  relevance parts:")
        for p in d.score_parts:
            score = "unknown" if p.get("score") is None else f"{p['score']:.0f}"
            typer.echo(f"    {p['name']:<15} {score:>7}  w={p['weight']:.2f}  {p['why']}")
    if d.snapshots:
        latest = d.snapshots[0]
        typer.echo(
            f"  latest snapshot {latest[0]:%Y-%m-%d}: open {latest[1]}, matching {latest[2]}, "
            f"senior {latest[3]}, remote {latest[4]}, India {latest[5]}, pay published {latest[6]}"
        )
    typer.echo(
        "  hiring trend: " + (str(d.trend) if d.trend else "not enough history (needs 4 snapshots)")
    )
    for at, old, new, actor, reason in d.decisions:
        typer.echo(f"  decision {at:%Y-%m-%d %H:%M} {old} -> {new} by {actor} ({reason or '-'})")
    for cid, other, other_id, sim, status in d.merge_candidates:
        typer.echo(
            f"  possible duplicate: {other} ({other_id}) similarity {sim} [{status}] "
            f"candidate={cid}"
        )


def _decide(company_id: str, status: str, reason: str | None, note: str | None) -> None:
    try:
        r = services().discovery.decide(ACTOR, company_id, status, reason=reason, note=note)
    except AppError as exc:
        _fail(exc)
        return
    word = "now" if r.applied else "already"
    typer.echo(f"{r.company.name} is {word} {r.company.status}.")
    for sid, name in r.subsidiaries:
        typer.echo(
            f"  Subsidiary not blocked: {name} ({sid}). Block it too with "
            f"`jobradar discover block {sid}`."
        )


@discover_app.command("approve")
def discover_approve(
    company_id: str,
    as_: Annotated[str, typer.Option("--as", help="approved, priority or watch")] = "approved",
    note: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Approve a company. Job runs then read its verified ATS boards."""
    if as_ not in ("approved", "priority", "watch"):
        typer.secho("--as must be approved, priority or watch", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    _decide(company_id, as_, None, note)


@discover_app.command("reject")
def discover_reject(
    company_id: str,
    reason: Annotated[str, typer.Option(help="not_relevant, no_india, services or other")],
    note: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Reject a suggestion. It is not proposed again for 180 days unless it improves a lot."""
    _decide(company_id, "rejected", reason, note)


@discover_app.command("block")
def discover_block(company_id: str, note: Annotated[str | None, typer.Option()] = None) -> None:
    """Block a company: its jobs are rejected and it is never suggested."""
    _decide(company_id, "blocked", None, note)


@discover_app.command("add")
def discover_add(
    url: str, name: Annotated[str | None, typer.Option(help="Company name")] = None
) -> None:
    """Seed a company from its website or ATS careers URL. Checked by the next run."""
    try:
        c = _ready().discovery.add_seed(ACTOR, url, name=name)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{c.name} [{c.status}] id={c.id}. Run `jobradar discover run` to check it.")


@discover_app.command("import")
def discover_import(file: Path) -> None:
    """Import seeds from a CSV with columns name and url (or domain). At most 1,000 rows."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        typer.secho(f"Cannot read {file}: {exc.strerror}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    try:
        counts = _ready().discovery.import_csv(ACTOR, text)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo("Imported: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


@discover_app.command("merges")
def discover_merges() -> None:
    """Possible duplicate companies waiting for your decision."""
    rows = services().discovery.merge_candidates()
    if not rows:
        typer.echo("No possible duplicates to review.")
        return
    for m in rows:
        typer.echo(
            f"{m.id}  {m.a[1]} [{m.a[2]}] <-> {m.b[1]} [{m.b[2]}]  "
            f"similarity {m.similarity}  {m.signals}"
        )


@discover_app.command("merge")
def discover_merge(
    candidate_id: str,
    keep_separate: Annotated[bool, typer.Option("--keep-separate")] = False,
    keep: Annotated[str | None, typer.Option(help="Id of the company to keep")] = None,
) -> None:
    """Merge a possible duplicate (or mark the pair as different companies)."""
    try:
        m = services().discovery.resolve_merge(
            ACTOR, candidate_id, "keep_separate" if keep_separate else "merge", keep=keep
        )
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{m.a[1]} and {m.b[1]}: {m.status.replace('_', ' ')}.")


@discover_app.command("runs")
def discover_runs(limit: Annotated[int, typer.Option(min=1, max=100)] = 5) -> None:
    """Recent discovery runs and their stage counts."""
    for run in services().discovery.list_runs(limit):
        typer.echo(f"{run.id} {run.status} started {run.started_at:%Y-%m-%d %H:%M}")
        for stage, status, counts, error in run.stages:
            if stage != "complete":
                typer.echo(f"  {stage:<9} {status:<9} {counts}{'  ' + error if error else ''}")


# ---------------------------------------------------------------- profile


@profile_app.command("import")
def profile_import(file: Path) -> None:
    """Import your private profile YAML as a new draft revision (approve it to use it)."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        typer.secho(f"Cannot read {file}: {exc.strerror}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    try:
        view = services().materials.import_profile(ACTOR, text)
    except AppError as exc:
        _fail(exc)
        return
    if view.unchanged:
        typer.echo(f"No change: the file matches profile revision {view.revision} ({view.status}).")
        return
    counts = ", ".join(f"{k} {v}" for k, v in sorted(view.counts.items()))
    typer.echo(f"Stored profile revision {view.revision} as a draft: {counts}.")
    typer.echo(f"Review it, then run: jobradar profile approve {view.revision}")


@profile_app.command("approve")
def profile_approve(revision: int) -> None:
    """Approve a profile revision. Only the approved revision feeds materials."""
    try:
        view = services().materials.approve_profile(ACTOR, revision)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Profile revision {view.revision} is approved.")


@profile_app.command("show")
def profile_show() -> None:
    """Profile revisions with claim counts (no contact details are printed)."""
    rows = services().materials.profiles()
    if not rows:
        typer.echo("No profile yet. Run: jobradar profile import FILE")
        return
    for v in rows:
        counts = ", ".join(f"{k} {n}" for k, n in sorted(v.counts.items()))
        typer.echo(f"rev {v.revision:<3} {v.status:<10} {counts}")
        if v.status == "approved":
            typer.echo(f"        sections: {', '.join(v.sections)}")


# ---------------------------------------------------------------- materials


def _print_material(m: Any) -> None:
    pages = (
        f"{m.page_count} page(s), target {m.page_limit}"
        if m.render_checked
        else "pages not checked (LibreOffice not found)"
    )
    cached = " (cached)" if m.cached else ""
    typer.echo(
        f"{m.kind:<12} {m.status.upper():<8} {m.mode:<8} {pages}{cached}\n"
        f"             {m.company} | {m.job_title}\n             id {m.id}"
    )
    if m.path:
        typer.echo(f"             file: {get_settings().data_dir / m.path}")
    report = m.validation
    llm = report.get("llm") or {}
    if llm:
        if llm.get("error"):
            typer.echo(
                f"             model: {llm.get('model')} failed ({llm['error']}); "
                "approved wording used"
            )
        else:
            typer.echo(
                f"             model: {llm.get('model')} kept {llm.get('accepted', 0)}, "
                f"rejected {llm.get('rejected', 0)} sentence(s)"
            )
    for r in report.get("rejected", [])[:5]:
        typer.echo(f"             rejected {r['where']}: {'; '.join(r['why'])[:160]}")
    for p in report.get("problems", [])[:5]:
        typer.echo(f"             problem {p['where']}: {'; '.join(p['problems'])[:160]}")
    if report.get("page_warning"):
        typer.echo(f"             warning: {report['page_warning']}")
    cov = m.keyword_coverage
    if cov:
        typer.echo(
            f"             JD keywords covered: {', '.join(cov.get('covered', [])) or '-'}; "
            f"in profile, not used: {', '.join(cov.get('in_profile_not_used', [])) or '-'}; "
            f"not in profile: {', '.join(cov.get('not_in_profile', [])) or '-'}"
        )


@materials_app.command("generate")
def materials_generate(
    job_id: str,
    kind: Annotated[str, typer.Option(help="resume_in, resume_us, cover_letter or all")] = "all",
    no_llm: Annotated[
        bool, typer.Option("--no-llm", help="Use only your approved wording")
    ] = False,
    force: Annotated[bool, typer.Option("--force", help="Generate again even if cached")] = False,
) -> None:
    """Generate materials for one job. Every sentence is checked against your claims."""
    kinds = ["resume_in", "resume_us", "cover_letter"] if kind == "all" else [kind]
    svc = services().materials
    for k in kinds:
        try:
            _print_material(svc.generate(ACTOR, job_id, k, tailor=not no_llm, force=force))
        except AppError as exc:
            _fail(exc)
            return


@materials_app.command("eval")
def materials_eval(
    top: Annotated[int, typer.Option(min=1, max=50, help="How many jobs")] = 10,
    no_llm: Annotated[bool, typer.Option("--no-llm")] = False,
    kind: Annotated[str, typer.Option(help="resume_in, resume_us, cover_letter or all")] = "all",
) -> None:
    """Generate materials for the top eligible jobs (one per company) and summarize."""
    svc = services().materials
    kinds = ["resume_in", "resume_us", "cover_letter"] if kind == "all" else [kind]
    totals: dict[str, int] = {}
    for job_id in svc.top_jobs(top):
        for k in kinds:
            try:
                m = svc.generate(ACTOR, job_id, k, tailor=not no_llm)
            except AppError as exc:
                _fail(exc)
                return
            _print_material(m)
            totals[m.status] = totals.get(m.status, 0) + 1
            llm = m.validation.get("llm") or {}
            totals["model_sentences_kept"] = totals.get("model_sentences_kept", 0) + int(
                llm.get("accepted", 0) or 0
            )
            totals["model_sentences_rejected"] = totals.get("model_sentences_rejected", 0) + int(
                llm.get("rejected", 0) or 0
            )
            totals["model_failures"] = totals.get("model_failures", 0) + (
                1 if llm.get("error") else 0
            )
    typer.echo("Totals: " + ", ".join(f"{k}={v}" for k, v in sorted(totals.items())))


@materials_app.command("list")
def materials_list(
    job: Annotated[str | None, typer.Option(help="Only this job id")] = None,
    limit: int = 30,
) -> None:
    try:
        rows = services().materials.list_materials(job, limit)
    except AppError as exc:
        _fail(exc)
        return
    for m in rows:
        typer.echo(
            f"{m.id}  {m.kind:<12} {m.status:<8} {m.mode:<8} "
            f"{m.company[:20]:<20} {m.job_title[:40]}"
        )


@materials_app.command("show")
def materials_show(material_id: str) -> None:
    try:
        _print_material(services().materials.show(material_id))
    except AppError as exc:
        _fail(exc)


@materials_app.command("llm")
def materials_llm() -> None:
    """Check that the AI in use answers and has the model (no profile data is sent)."""
    model, available, error = services().materials.llm_status()
    if error:
        typer.secho(f"Model server: {error}", fg=typer.colors.YELLOW)
        raise typer.Exit(code=1)
    found = model in available or any(a.startswith(f"{model}:") for a in available)
    typer.echo(f"Configured model: {model} ({'available' if found else 'NOT pulled'})")
    typer.echo(f"Models on the server: {', '.join(available) or 'none'}")


# ---------------------------------------------------------------- which AI writes


feeds_app = typer.Typer(help="Add your own job sources.", no_args_is_help=True)
app.add_typer(feeds_app, name="feeds")


def _print_source(found: Any) -> None:
    typer.echo(f"{found.level}: {found.message}")
    if found.jobs:
        typer.echo(f"  {found.url}  {found.jobs} jobs")
    for j in found.sample:
        typer.echo(f"  - {j.title}, {j.company}" + (f" ({j.location})" if j.location else ""))


@feeds_app.command("check")
def feeds_check(url: str, company: Annotated[str | None, typer.Option()] = None) -> None:
    """What JobRadar could read at a careers page or feed link. Nothing is added."""
    try:
        _print_source(_ready().own_sources.check(url, company=company))
    except AppError as exc:
        _fail(exc)


@feeds_app.command("add")
def feeds_add(
    url: str,
    company: Annotated[str | None, typer.Option(help="When all its jobs are at one")] = None,
    name: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Check a link and add the company board or job feed found there."""
    try:
        found = _ready().own_sources.add(ACTOR, url, name=name, company=company)
        _print_source(found)
        typer.echo(f"Added. {found.note}".strip())
    except AppError as exc:
        _fail(exc)


@feeds_app.command("list")
def feeds_list() -> None:
    """Job feeds you added."""
    for f in _ready().own_sources.list_feeds():
        state = "paused" if f.paused else f.last_error or f"{f.last_job_count or 0} jobs last time"
        typer.echo(f"{f.id}  {f.name:<30} {state}")


@feeds_app.command("pause")
def feeds_pause(feed_id: str) -> None:
    """Stop reading a feed for now."""
    _pause_feed(feed_id, True)


@feeds_app.command("resume")
def feeds_resume(feed_id: str) -> None:
    """Read a paused feed again."""
    _pause_feed(feed_id, False)


def _pause_feed(feed_id: str, paused: bool) -> None:
    try:
        view = _ready().own_sources.set_paused(ACTOR, feed_id, paused)
        typer.echo(f"{view.name}: {'paused' if view.paused else 'on'}")
    except AppError as exc:
        _fail(exc)


@feeds_app.command("remove")
def feeds_remove(feed_id: str) -> None:
    """Remove a feed. Jobs it already brought stay."""
    try:
        typer.echo(f"Removed {_ready().own_sources.remove(ACTOR, feed_id)}")
    except AppError as exc:
        _fail(exc)


ai_app = typer.Typer(help="Choose which AI writes with you.", no_args_is_help=True)
app.add_typer(ai_app, name="ai")


def _print_ai(view: Any) -> None:
    typer.echo(f"In use: {view.label}")
    for p in view.providers:
        if p.has_key or p.model:
            typer.echo(
                f"  {p.provider:<8} {p.model or 'no model chosen':<30} "
                f"{p.used.tokens:,} of {p.monthly_token_limit:,} tokens this month"
                + (f"  last test: {p.last_error}" if p.last_error else "")
            )


@ai_app.command("status")
def ai_status() -> None:
    """The AI in use, and what each outside provider used this month."""
    _print_ai(_ready().ai.view())


@ai_app.command("use")
def ai_use(
    provider: Annotated[str, typer.Argument(help="local, or a provider set up in Settings, AI")],
) -> None:
    """Switch. Add keys in the web app under Settings, AI."""
    try:
        _print_ai(_ready().ai.use(ACTOR, provider))
    except AppError as exc:
        _fail(exc)


# ---------------------------------------------------------------- web


auth_app = typer.Typer(help="Web sign-in for the owner.", no_args_is_help=True)
app.add_typer(auth_app, name="auth")

LOOPBACK = ("127.0.0.1", "localhost", "::1")


@auth_app.command("set-password")
def auth_set_password(
    username: Annotated[str, typer.Option(prompt=True, help="Web sign-in name")] = "owner",
) -> None:
    """Set (or change) the web password. Signs out every browser session."""
    password = typer.prompt("Password (12+ characters)", hide_input=True, confirmation_prompt=True)
    try:
        services().auth.set_password(ACTOR, username, password)
    except AppError as exc:
        _fail(exc)
    typer.echo("Web password set. All browser sessions were signed out.")


@auth_app.command("sign-out-all")
def auth_sign_out_all() -> None:
    """End every browser session."""
    count = services().auth.revoke_all(ACTOR)
    typer.echo(f"Signed out {count} session(s).")


@app.command("api")
def api(
    host: Annotated[str | None, typer.Option(help="Default: JR_API_HOST (127.0.0.1)")] = None,
    port: Annotated[int | None, typer.Option(help="Default: JR_API_PORT (8765)")] = None,
    allow_remote: Annotated[
        bool, typer.Option("--allow-remote", help="Listen on a non-loopback address")
    ] = False,
    scheduler: Annotated[
        bool, typer.Option(help="Run schedules and queued work in this process")
    ] = True,
    telegram: Annotated[bool, typer.Option(help="Run the Telegram bot in this process")] = True,
) -> None:
    """Start the web server (API + owner page) and the scheduler."""
    import uvicorn  # noqa: PLC0415 (only the server needs it)

    from jobradar.interfaces.api.app import create_app  # noqa: PLC0415

    settings = get_settings()
    issues = check_settings(settings)
    _print_issues(issues)
    if errors(issues):
        typer.secho(
            "Not starting: fix the configuration errors above.", fg=typer.colors.RED, err=True
        )
        raise typer.Exit(code=2)
    host = host or settings.api_host
    if port is not None:
        settings.api_port = port
    if host not in LOOPBACK and not allow_remote:
        typer.secho(
            f"Refusing to listen on {host}: JobRadar holds private data. Use 127.0.0.1, "
            "or pass --allow-remote behind a VPN such as Tailscale.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)
    svc = services()
    if not svc.auth.has_owner():
        typer.secho(
            "No web password yet. Run `jobradar auth set-password` first.",
            fg=typer.colors.YELLOW,
            err=True,
        )
    from jobradar.observability import files  # noqa: PLC0415

    limits = files.raise_limit()  # launchd starts agents with only 256 (KI-16)
    if limits is not None:
        typer.echo(f"Open-file limit: {limits[0]}")
    watch = files.FileWatch(settings.data_dir)
    watch.start()
    bot = None
    svc.apply_assist.recover()  # a browser window never survives a restart
    if scheduler:
        svc.worker.start()
    # SaaS: the official bot uses the webhook; polling would remove it (deleteWebhook).
    if telegram and svc.settings.telegram_enabled and svc.settings.mode is Mode.SELF_HOSTED:
        from jobradar.interfaces.telegram.bot import TelegramBotRunner  # noqa: PLC0415

        bot = TelegramBotRunner(svc)
        bot.start()
    if svc.official_bot is not None and svc.telegram_links.available:
        _start_official_delivery(svc)
    typer.echo(f"{brand_from(settings).name} is running at http://{host}:{settings.api_port}")
    try:
        uvicorn.run(
            create_app(svc),
            host=host,
            port=settings.api_port,
            log_level="warning",
            access_log=False,  # access logs would hold job ids and paths; the API logs errors
            proxy_headers=False,
            server_header=False,
        )
    finally:
        watch.stop()
        if bot is not None:
            bot.stop()
        svc.worker.stop()


# ------------------------------------------------------------------ schedules

schedules_app = typer.Typer(help="Recurring runs.", no_args_is_help=True)
app.add_typer(schedules_app, name="schedules")


def _print_schedule(s: Any) -> None:
    state = "on " if s.enabled else "off"
    nxt = "-"
    if s.next_run_at:
        from zoneinfo import ZoneInfo  # noqa: PLC0415

        nxt = s.next_run_at.astimezone(ZoneInfo(s.timezone)).strftime("%a %d %b %H:%M")
    typer.echo(f"{s.id}  {state}  {s.kind:<17} {s.cron:<15} {s.timezone:<14} next {nxt}  {s.name}")


@schedules_app.command("list")
def schedules_list() -> None:
    for s in services().schedules.all():
        _print_schedule(s)


@schedules_app.command("add")
def schedules_add(
    name: str,
    cron: Annotated[str, typer.Argument(help="Preset (e.g. every_6_hours) or cron '0 9 * * *'")],
    kind: Annotated[
        str, typer.Option(help="pipeline, company_discovery, gmail_sync or backup")
    ] = "pipeline",
    timezone: Annotated[str, typer.Option(help="IANA timezone")] = "Asia/Kolkata",
) -> None:
    try:
        _print_schedule(services().schedules.create(ACTOR, name, kind, cron, timezone=timezone))
    except AppError as exc:
        _fail(exc)


@schedules_app.command("set")
def schedules_set(
    schedule_id: str,
    cron: Annotated[str | None, typer.Option(help="New preset or cron")] = None,
    name: Annotated[str | None, typer.Option()] = None,
    timezone: Annotated[str | None, typer.Option()] = None,
) -> None:
    try:
        view = services().schedules.update(
            ACTOR, schedule_id, name=name, cron=cron, timezone=timezone
        )
    except AppError as exc:
        _fail(exc)
        return
    _print_schedule(view)


@schedules_app.command("pause")
def schedules_pause(schedule_id: str) -> None:
    try:
        _print_schedule(services().schedules.set_enabled(ACTOR, schedule_id, False))
    except AppError as exc:
        _fail(exc)


@schedules_app.command("resume")
def schedules_resume(schedule_id: str) -> None:
    try:
        _print_schedule(services().schedules.set_enabled(ACTOR, schedule_id, True))
    except AppError as exc:
        _fail(exc)


@schedules_app.command("delete")
def schedules_delete(schedule_id: str) -> None:
    try:
        services().schedules.delete(ACTOR, schedule_id)
    except AppError as exc:
        _fail(exc)
    typer.echo("Deleted.")


@schedules_app.command("preview")
def schedules_preview(cron: str, timezone: Annotated[str, typer.Option()] = "Asia/Kolkata") -> None:
    try:
        for when in services().schedules.preview(cron, timezone):
            typer.echo(_dt(when))
    except AppError as exc:
        _fail(exc)


# -------------------------------------------------------------------- service

service_app = typer.Typer(help="Start JobRadar automatically (macOS).", no_args_is_help=True)
app.add_typer(service_app, name="service")


@service_app.command("install")
def service_install() -> None:
    """Start the server at login and restart it if it stops (a launchd agent)."""
    from jobradar.interfaces.cli import launchd  # noqa: PLC0415

    try:
        path = launchd.install(Path.cwd())
    except launchd.ServiceError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Installed {path}. JobRadar now starts at login and restarts if it stops.")
    typer.echo("Logs: data/server.log. Stop it with `jobradar service uninstall`.")


@service_app.command("uninstall")
def service_uninstall() -> None:
    """Stop the server and remove the launchd agent."""
    from jobradar.interfaces.cli import launchd  # noqa: PLC0415

    try:
        removed = launchd.uninstall()
    except launchd.ServiceError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    typer.echo("Removed." if removed else "Not installed.")


@service_app.command("status")
def service_status() -> None:
    from jobradar.interfaces.cli import launchd  # noqa: PLC0415

    typer.echo(launchd.status())


# ------------------------------------------------------------------- secrets

secrets_app = typer.Typer(help="Keys for secrets stored at rest.", no_args_is_help=True)
app.add_typer(secrets_app, name="secrets")


@secrets_app.command("init")
def secrets_init() -> None:
    """Create the data key (data/secrets/data_key, mode 600) if it does not exist."""
    from jobradar.infrastructure.crypto import init_data_key  # noqa: PLC0415

    path, created = init_data_key(services().settings.data_dir)
    if created:
        typer.echo(f"Created {path}. Back it up privately: without it, stored secrets are lost.")
    else:
        typer.echo(f"{path} already exists; nothing changed.")


# ------------------------------------------------------------------ telegram


def _start_official_delivery(svc: Any, every_s: float = 5.0) -> None:
    """SaaS: send waiting Telegram messages through the official bot (M5.5b)."""
    import threading  # noqa: PLC0415

    from jobradar.interfaces.telegram.official import OfficialDelivery  # noqa: PLC0415

    delivery = OfficialDelivery(svc.telegram_links, svc.notifications, svc.search,
                                svc.official_bot)  # fmt: skip

    def loop() -> None:
        while True:
            try:
                delivery.run_once()
            except Exception as exc:  # the loop must survive anything
                typer.echo(f"Official bot delivery failed: {type(exc).__name__}", err=True)
            threading.Event().wait(every_s)

    threading.Thread(target=loop, name="jr-official-bot", daemon=True).start()


telegram_app = typer.Typer(
    help="Your Telegram bot (created by you in @BotFather).", no_args_is_help=True
)
app.add_typer(telegram_app, name="telegram")


def _print_tg(st: Any) -> None:
    typer.echo(
        f"Bot:     {st.status}"
        + (f" · @{st.bot_username} (id {st.bot_id})" if st.bot_username else "")
    )
    if st.fingerprint:
        typer.echo(f"Token:   stored encrypted · fingerprint {st.fingerprint}")
    if st.heartbeat_at:
        typer.echo(f"Polling: last heartbeat {_dt(st.heartbeat_at)}")
    if st.last_error:
        typer.echo(f"Error:   {st.last_error}")
    if st.linked_user_id:
        typer.echo(f"Linked:  {st.linked_name} · id {st.linked_user_id} · delivery {st.delivery}")
    else:
        typer.echo("Linked:  nobody yet (run `jobradar telegram pair`)")


@telegram_app.command("set-token")
def telegram_set_token(
    rotate: Annotated[bool, typer.Option(help="Replace the token of the same bot")] = False,
) -> None:
    """Connect your bot. Paste the token from @BotFather (input is hidden)."""
    token = typer.prompt("Bot token from @BotFather", hide_input=True)
    try:
        st = services().telegram.set_token(ACTOR, token, rotate=rotate)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo("Token checked with Telegram and stored encrypted.")
    _print_tg(st)
    typer.echo("The running server picks it up within a few seconds.")


@telegram_app.command("set-webhook")
def telegram_set_webhook(
    origin: Annotated[
        str, typer.Argument(help="Public https origin, e.g. https://app.example.com")
    ],
) -> None:
    """SaaS: register the official bot's webhook with Telegram (JR_OFFICIAL_BOT_TOKEN etc.)."""
    svc = services()
    s = svc.settings
    if s.mode is not Mode.SAAS or svc.official_bot is None:
        typer.echo("Only for SaaS with the official bot configured.", err=True)
        raise typer.Exit(1)
    if s.telegram_webhook_path is None or s.telegram_webhook_secret is None:
        typer.echo("Set JR_TELEGRAM_WEBHOOK_PATH and JR_TELEGRAM_WEBHOOK_SECRET first.", err=True)
        raise typer.Exit(1)
    if not origin.startswith("https://"):
        typer.echo("Telegram only calls https:// webhooks.", err=True)
        raise typer.Exit(1)
    from jobradar.infrastructure.telegram.client import TelegramError  # noqa: PLC0415
    from jobradar.interfaces.telegram.official import COMMANDS as OFFICIAL  # noqa: PLC0415

    api = svc.official_bot()
    try:
        url = f"{origin.rstrip('/')}/api/v2/telegram/webhook/"
        api.set_webhook(url + s.telegram_webhook_path.get_secret_value(),
                        s.telegram_webhook_secret.get_secret_value())  # fmt: skip
        api.set_my_commands(OFFICIAL)
    except TelegramError as exc:
        typer.echo(f"Telegram refused: {exc.description}", err=True)
        raise typer.Exit(1) from exc
    finally:
        api.close()
    typer.echo(f"Webhook set to {url}<secret path>. Commands registered.")


@telegram_app.command("status")
def telegram_status() -> None:
    _print_tg(services().telegram.status())


@telegram_app.command("disconnect")
def telegram_disconnect() -> None:
    """Stop the bot and delete the stored token."""
    _print_tg(services().telegram.disconnect(ACTOR))


@telegram_app.command("unlink")
def telegram_unlink() -> None:
    typer.echo("Unlinked." if services().telegram.unlink(ACTOR) else "Nobody was linked.")


@telegram_app.command("pair")
def telegram_pair(
    wait: Annotated[int, typer.Option(help="Seconds to wait for /start")] = 600,
) -> None:
    """Link your Telegram account: open the link on your phone, then confirm here."""
    import time  # noqa: PLC0415

    svc = services()
    try:
        code = svc.telegram.issue_pairing(ACTOR)
    except AppError as exc:
        _fail(exc)
        return
    if code.link:
        typer.echo(f"Open this on your phone and tap Start:\n  {code.link}")
    typer.echo(f"Or send the bot: /start {code.code}")
    typer.echo(f"The code works once and expires at {_dt(code.expires_at)}. Waiting…")
    deadline = time.monotonic() + max(10, min(wait, 600))
    while time.monotonic() < deadline:
        claims = svc.telegram.pending_claims()
        if claims:
            c = claims[0]
            typer.echo(
                f"\nTelegram account: {c.name} · id {c.user_id} · check phrase {c.check_phrase}"
            )
            if typer.confirm("Is this you? Link it", default=False):
                link = svc.telegram.confirm(ACTOR, c.id)
                svc.notifications.text(
                    f"linked:{c.id}",
                    f"✅ Linked to {brand_from(svc.settings).name}. "
                    "Send /help to see what I can do.",
                )
                typer.echo(f"Linked {link.name} (id {link.user_id}).")
            else:
                svc.telegram.reject(ACTOR, c.id)
                typer.echo("Rejected. Nothing was linked.")
            return
        time.sleep(2)
    typer.echo("No /start received in time. Run `jobradar telegram pair` again.")
    raise typer.Exit(code=1)


@telegram_app.command("test")
def telegram_test() -> None:
    """Queue a test message (the running server sends it)."""
    svc = services()
    if svc.telegram.linked() is None:
        typer.echo("No linked account yet. Run `jobradar telegram pair`.")
        raise typer.Exit(code=1)
    import secrets as _secrets  # noqa: PLC0415

    svc.notifications.text(
        f"test:{_secrets.token_hex(4)}", f"🔔 Test message from {brand_from(svc.settings).name}."
    )
    typer.echo("Test message queued; it arrives within a few seconds if the server is running.")


# ------------------------------------------------------------------- gmail

gmail_app = typer.Typer(
    help="Gmail: job alerts and replies from employers, and application drafts.",
    no_args_is_help=True,
)
app.add_typer(gmail_app, name="gmail")


def _print_gmail(st: Any) -> None:
    number = f"  (account {st.id})" if st.id else ""
    typer.echo(f"Gmail:    {st.status}" + (f" · {st.email}" if st.email else "") + number)
    if st.fingerprint:
        typer.echo(f"Sign-in:  stored encrypted · fingerprint {st.fingerprint} · "
                   + ("reads mail, saves drafts" if st.can_draft else "read-only"))  # fmt: skip
    if st.last_sync_at:
        typer.echo(f"Synced:   {_dt(st.last_sync_at)} · {st.last_sync_count} new job emails")
    if st.last_error:
        typer.echo(f"Error:    {st.last_error}")
    f = st.filters
    typer.echo(
        f"Filters:  label {f.get('label') or '(none)'} · extra senders "
        f"{', '.join(f.get('senders') or []) or '(none)'} · first sync looks back "
        f"{f.get('lookback_days')} days"
    )
    typer.echo(f"Review:   {st.pending_review} email(s) waiting")


def _gmail_account(svc: Any, email: str | None) -> int | None:
    """The account an ``--account`` option names, by address or number."""
    if email is None:
        return None
    wanted = email.strip().lower()
    for a in svc.gmail.accounts():
        if wanted in (str(a.id), (a.email or "").lower()):
            return int(a.id)
    raise NotFoundError(f"No Gmail account {email}. See them with: jobradar gmail status")


AccountOption = Annotated[
    str | None, typer.Option("--account", help="Which account: its address or its number")
]


@gmail_app.command("connect")
def gmail_connect(
    client_file: Annotated[
        Path | None,
        typer.Option(
            help="OAuth client JSON (Desktop app). Default: data/secrets/gmail_client.json, "
            "or the client saved at the last connect when that file is gone"
        ),
    ] = None,
    browser: Annotated[bool, typer.Option(help="Open the sign-in page automatically")] = True,
    timeout: Annotated[int, typer.Option(help="Seconds to wait for the sign-in")] = 300,
    drafts: Annotated[
        bool | None,
        typer.Option(
            help="Also let JobRadar save application emails as Gmail drafts. Without this "
            "option, an account keeps what it had"
        ),
    ] = None,
) -> None:
    """Connect a Gmail account, or sign in to one again. Opens Google's sign-in page in
    your browser. Run it once for each account."""
    import secrets as _secrets  # noqa: PLC0415
    import webbrowser  # noqa: PLC0415

    from jobradar.infrastructure.gmail.oauth import (  # noqa: PLC0415
        LoopbackReceiver,
        OAuthError,
        authorization_url,
        pkce_pair,
        read_client_file,
    )

    svc = services()
    explicit = client_file is not None
    client_file = client_file or svc.settings.data_dir / "secrets" / "gmail_client.json"
    stored = None
    try:
        client = read_client_file(client_file)
    except OAuthError as exc:
        stored = None if explicit or exc.code != "missing_file" else svc.gmail.stored_client()
        if stored is None:
            typer.echo(f"Error: {exc}")
            raise typer.Exit(code=1) from None
        client = stored
        typer.echo("Using the Google client saved at your last connect.")
    if drafts is None:
        drafts = any(a.can_draft for a in svc.gmail.accounts())
    state = _secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    receiver = LoopbackReceiver(state)
    url = authorization_url(client, receiver.redirect_uri, state, challenge, drafts=drafts)
    typer.echo("Sign in with a Google account that receives your job emails.")
    if drafts:
        typer.echo(
            "JobRadar asks to read your mail and to save drafts. Google words the second one\n"
            '"Manage drafts and send emails"; JobRadar has no code that sends, changes or\n'
            "deletes mail. You can untick it: reading still works."
        )
    else:
        typer.echo("JobRadar asks only to READ your mail; it can never send, change or delete it.")
    typer.echo(f"\nIf the browser does not open, visit:\n{url}\n")
    if browser:
        webbrowser.open(url)
    try:
        code = receiver.wait(timeout)
        st = svc.gmail.connect(ACTOR, client, code, receiver.redirect_uri, verifier, drafts=drafts)
    except OAuthError as exc:
        typer.echo(f"Error: {exc}")
        raise typer.Exit(code=1) from None
    except AppError as exc:
        _fail(exc)
        return
    finally:
        receiver.close()
    typer.echo("Connected.")
    _print_gmail(st)
    if stored is None:
        typer.echo(
            f"You can now delete {client_file}: its contents are stored encrypted, and a "
            "later `jobradar gmail connect` reuses them."
        )
    typer.echo("Run `jobradar gmail sync` to check now; the server also checks every hour.")


@gmail_app.command("status")
def gmail_status() -> None:
    """Every connected account."""
    gmail = services().gmail
    for i, account in enumerate(gmail.accounts() or [gmail.status()]):
        if i:
            typer.echo("")
        _print_gmail(account)


@gmail_app.command("disconnect")
def gmail_disconnect(
    account: AccountOption = None,
    revoke: Annotated[bool, typer.Option(help="Also revoke JobRadar's access at Google")] = True,
) -> None:
    """Delete the stored sign-in (and revoke it at Google)."""
    svc = services()
    try:
        if account is None and sum(1 for a in svc.gmail.accounts() if a.fingerprint) > 1:
            raise ValidationFailedError("Several accounts are connected. Name one with --account.")
        view = svc.gmail.disconnect(ACTOR, account_id=_gmail_account(svc, account), revoke=revoke)
    except AppError as exc:
        _fail(exc)
        return
    _print_gmail(view)


@gmail_app.command("filters")
def gmail_filters(
    sender: Annotated[
        list[str] | None, typer.Option(help="Extra sender address or domain (repeatable)")
    ] = None,
    clear_senders: Annotated[bool, typer.Option(help="Remove all extra senders")] = False,
    label: Annotated[str | None, typer.Option(help="Only sync this Gmail label")] = None,
    no_label: Annotated[bool, typer.Option(help="Stop limiting the sync to a label")] = False,
    lookback: Annotated[int | None, typer.Option(help="Days the first sync looks back")] = None,
    account: AccountOption = None,
) -> None:
    """Choose what the sync reads. Without options, shows the current filters."""
    svc = services()
    senders = [] if clear_senders else (list(sender) if sender else None)
    try:
        st = svc.gmail.set_filters(
            ACTOR, account_id=_gmail_account(svc, account), senders=senders, label=label,
            clear_label=no_label, lookback_days=lookback,
        )  # fmt: skip
    except AppError as exc:
        _fail(exc)
        return
    _print_gmail(st)


@gmail_app.command("sync")
def gmail_sync(
    max_messages: Annotated[int, typer.Option("--max", help="At most this many emails")] = 200,
    account: AccountOption = None,
) -> None:
    """Check Gmail now for new job emails, in every account."""
    svc = services()
    try:
        result = svc.gmail.sync(
            ACTOR, max_messages=max_messages, account_id=_gmail_account(svc, account)
        )
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(
        f"Looked at {result.listed} emails ({result.skipped_known} seen before); "
        f"{result.stored} new job emails, {result.to_review} to review."
    )
    for kind, count in sorted(result.by_kind.items()):
        typer.echo(f"  {kind}: {count}")
    if result.unreadable:
        typer.echo(f"  unreadable (skipped): {result.unreadable}")
    for problem in result.failed:
        typer.echo(f"  could not read {problem}")


@gmail_app.command("reclassify")
def gmail_reclassify() -> None:
    """Label stored job emails again with the current rules. Your accept/dismiss
    decisions are kept; suggestions that no longer hold are withdrawn."""
    try:
        r = services().gmail.reclassify(ACTOR)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(
        f"Checked {r.checked} emails: {r.changed} relabelled, {r.withdrawn} suggestions "
        f"withdrawn, {r.became_other} not job-related, {r.leads} jobs found in alerts."
    )


@gmail_app.command("parse")
def gmail_parse(
    files: Annotated[list[Path], typer.Argument(help="Saved .eml files (read locally)")],
) -> None:
    """Show how JobRadar labels saved emails and which jobs it reads from them.
    Nothing is stored and no link is opened."""
    from jobradar.domain.email import (  # noqa: PLC0415
        EmailParseError,
        alert_leads,
        classify,
        parse_rfc822,
    )

    for path in files:
        try:
            parsed = parse_rfc822(path.read_bytes())
        except (OSError, EmailParseError) as exc:
            typer.echo(f"{path.name}: unreadable ({type(exc).__name__})")
            continue
        label = classify(parsed)
        typer.echo(f"{path.name}: {label.kind} ({label.confidence}) · {label.platform or '-'}"
                   f" · {'; '.join(label.evidence)}")  # fmt: skip
        for lead in alert_leads(parsed):
            typer.echo("  • " + _lead_line(dataclasses.asdict(lead)))


def _lead_line(lead: dict[str, Any]) -> str:
    bits = [str(lead.get("title") or "?")]
    for key in ("company", "location", "experience", "salary"):
        if lead.get(key):
            bits.append(str(lead[key]))
    return " · ".join(bits)


@gmail_app.command("emails")
def gmail_emails(
    review: Annotated[bool, typer.Option(help="Only emails waiting for your review")] = False,
    kind: Annotated[str | None, typer.Option(help="job_alert, rejection, interview, ...")] = None,
    limit: Annotated[int, typer.Option(help="How many")] = 30,
) -> None:
    """Job emails found so far, newest first."""
    try:
        items = services().gmail.messages(
            kind=kind, review="pending" if review else None, limit=limit
        )
    except AppError as exc:
        _fail(exc)
        return
    if not items:
        typer.echo("No job emails.")
    for e in items:
        who = e.company_name or e.company_hint or e.sender_domain
        job = f" → {e.job_title}" if e.job_title else ""
        flag = f" [review: {e.suggested_status}]" if e.review_state == "pending" else ""
        typer.echo(
            f"{str(e.id)[:8]}  {_dt(e.received_at)}  {e.kind:<20} {who}{job}{flag}\n"
            f"          {e.subject[:100]}"
        )


@gmail_app.command("show")
def gmail_show(email_id: str) -> None:
    """One email: label, evidence, match and a short redacted excerpt."""
    try:
        e = services().gmail.get(email_id)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"{e.kind} ({e.confidence}) · {_dt(e.received_at)} · {e.review_state}")
    typer.echo(f"From:    {e.sender}\nSubject: {e.subject}")
    if e.evidence:
        typer.echo("Why:     " + "; ".join(e.evidence))
    if e.company_name or e.job_title:
        typer.echo(f"Match:   {e.company_name or '-'} / {e.job_title or '-'} ({e.match_reason})")
    if e.suggested_status:
        typer.echo(f"Suggests tracker status: {e.suggested_status}")
    for lead in e.leads:
        typer.echo(f"  lead: {_lead_line(lead)}" + (f" · {lead['url']}" if lead.get("url") else ""))
    if e.excerpt:
        typer.echo("\n" + e.excerpt[:1500])


@gmail_app.command("accept")
def gmail_accept(
    email_id: str,
    job: Annotated[str | None, typer.Option(help="Job id, when the email matched none")] = None,
    status: Annotated[str | None, typer.Option(help="Status instead of the suggestion")] = None,
) -> None:
    """Apply what an email says to your tracker."""
    try:
        e = services().gmail.accept(ACTOR, email_id, job_ref=job, status=status)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Done: {e.job_title} updated from this email.")


@gmail_app.command("dismiss")
def gmail_dismiss(email_id: str) -> None:
    """Mark an email as reviewed without changing the tracker."""
    try:
        services().gmail.dismiss(ACTOR, email_id)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo("Dismissed.")


# ------------------------------------------------------------------ backups

backup_app = typer.Typer(
    help="Encrypted backups of the database and your files, with restore tests.",
    no_args_is_help=True,
)
app.add_typer(backup_app, name="backup")


@backup_app.command("create")
def backup_create(
    verify: Annotated[bool, typer.Option(help="Run a restore test afterwards")] = True,
) -> None:
    """Back up now (data/backups, encrypted with your data key)."""
    svc = services()
    try:
        made = svc.backups.create(ACTOR)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Created {made.name} ({made.size_bytes // 1024} KB, {made.files} files).")
    typer.echo("Rows: " + ", ".join(f"{k} {v}" for k, v in sorted(made.tables.items())))
    if made.pruned:
        typer.echo(
            f"Removed {len(made.pruned)} old backup(s) (keeps 7 daily, 4 weekly, 6 monthly)."
        )
    if verify:
        _print_verify(svc.backups.verify(ACTOR, made.name))
    typer.echo(
        "Keep a private copy of data/secrets/data_key somewhere else (for example a password "
        "manager). Without it no backup can be opened."
    )


def _print_verify(result: Any) -> None:
    if result.ok:
        typer.echo(f"Restore test passed for {result.name} (schema {result.revision}).")
        return
    typer.echo(f"RESTORE TEST FAILED for {result.name}:")
    for problem in result.problems:
        typer.echo(f"  - {problem}")
    raise typer.Exit(code=1)


@backup_app.command("list")
def backup_list() -> None:
    svc = services()
    items = svc.backups.all()
    if not items:
        typer.echo("No backups yet. Run `jobradar backup create`.")
        return
    for b in items:
        typer.echo(f"{b.name}  {_dt(b.created_at)}  {b.size_bytes // 1024} KB")
    last = svc.backups.last_verified()
    typer.echo(f"Last restore test: {last[0]} at {_dt(last[1])}" if last else
               "Last restore test: never")  # fmt: skip


@backup_app.command("verify")
def backup_verify(
    name: Annotated[str | None, typer.Argument(help="Backup file name; default: newest")] = None,
) -> None:
    """Restore a backup into a throwaway database and check it."""
    try:
        _print_verify(services().backups.verify(ACTOR, name))
    except AppError as exc:
        _fail(exc)


@backup_app.command("restore")
def backup_restore(
    name: Annotated[str, typer.Argument(help="Backup file name from `jobradar backup list`")],
    i_understand: Annotated[
        bool, typer.Option("--i-understand", help="Confirm: replaces ALL current data")
    ] = False,
    files: Annotated[bool, typer.Option(help="Also restore materials and profile files")] = True,
) -> None:
    """Replace the database with a backup. Stop the server first (`jobradar service uninstall`
    or `launchctl bootout`), then start it again afterwards."""
    if not i_understand:
        typer.echo("This replaces ALL current JobRadar data with the backup. Take a fresh backup "
                   "first, stop the server, then run again with --i-understand.")  # fmt: skip
        raise typer.Exit(code=2)
    try:
        result = services().backups.restore(ACTOR, name, files=files)
    except AppError as exc:
        _fail(exc)
        return
    typer.echo(f"Restored {result.name}. Rows: "
               + ", ".join(f"{k} {v}" for k, v in sorted(result.tables.items())))  # fmt: skip


# ------------------------------------------------------------------ doctor

_MARK = {"ok": ("OK  ", typer.colors.GREEN), "warn": ("WARN", typer.colors.YELLOW),
         "fail": ("FAIL", typer.colors.RED), "skip": ("--  ", None)}  # fmt: skip


@app.command("purge")
def purge() -> None:
    """Delete expired transient data now (also runs before each nightly backup)."""
    removed = services().retention.purge()
    for kind, count in removed.items():
        typer.echo(f"{kind:<16} {count}")
    typer.echo(f"Removed {sum(removed.values())} expired rows. Your own records are untouched.")


@app.command("doctor")
def doctor() -> None:
    """Check everything JobRadar depends on. Exits 1 if anything is broken."""
    from jobradar.application.doctor import worst  # noqa: PLC0415

    report = services().doctor.run()
    for check in report:
        label, colour = _MARK.get(check.level, ("?   ", None))
        typer.secho(f"{label}  {check.name:<12} {check.detail}", fg=colour)
        if check.hint and check.level != "ok":
            typer.echo(f"{'':18}{check.hint}")
    overall = worst(report)
    typer.echo("")
    typer.echo({"ok": "All good.", "warn": "Working, with warnings above.",
                "fail": "Something is broken; see FAIL above."}[overall])  # fmt: skip
    if overall == "fail":
        raise typer.Exit(code=1)


# ---------------------------------------------------------------- fx

fx_app = typer.Typer(
    help="Reference exchange rates, for approximate USD equivalents of pay.",
    no_args_is_help=True,
)
app.add_typer(fx_app, name="fx")


@fx_app.command("list")
def fx_list() -> None:
    """The newest stored rate per currency (units per 1 USD)."""
    rates = services().fx.latest()
    if not rates:
        typer.echo("No rates stored. Add one with `jobradar fx set` or fetch with `fx refresh`.")
    for r in rates:
        typer.echo(f"{r.quote}  {r.rate:>16}  {r.as_of}  {r.source}")


@fx_app.command("set")
def fx_set(
    currency: Annotated[str, typer.Argument(help="ISO code, e.g. INR")],
    per_usd: Annotated[str, typer.Argument(help="Units of the currency per 1 USD, e.g. 84.2")],
) -> None:
    """Store your own rate for today; it wins over published rates for the same day."""
    svc = services()
    try:
        rate = svc.fx.set_rate(ACTOR, currency, Decimal(per_usd))
    except (AppError, InvalidOperation) as exc:
        if isinstance(exc, AppError):
            _fail(exc)
            return
        typer.secho("The rate must be a number.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    changed = svc.compensation.reconvert()
    typer.echo(f"1 USD = {rate.rate} {rate.quote} ({rate.as_of}); {changed} pay amounts updated.")


@fx_app.command("refresh")
def fx_refresh() -> None:
    """Fetch today's ECB reference rates (free, public) plus the fixed dollar pegs."""
    svc = services()
    try:
        rates = svc.fx.refresh(ACTOR)
    except AppError as exc:
        _fail(exc)
        return
    changed = svc.compensation.reconvert()
    typer.echo(f"Stored {len(rates)} rates as of {rates[0].as_of}; {changed} pay amounts updated.")


# ---------------------------------------------------------------- roles

roles_app = typer.Typer(
    help="Role families and skills: how jobs are classified (ROLE_TAXONOMY).",
    no_args_is_help=True,
)
app.add_typer(roles_app, name="roles")


@roles_app.command("classify")
def roles_classify(
    title: Annotated[str, typer.Argument(help="A job title, e.g. 'Senior Java Developer'")],
) -> None:
    """Show the role families and seniority a title maps to. Reads nothing stored."""
    mappings = role_taxonomy.classify(title)
    level = role_taxonomy.seniority(title) or "not stated"
    if not mappings:
        typer.echo(f"No role family (seniority: {level}).")
        return
    for m in mappings:
        typer.echo(f"{m.family:<22} {m.confidence:.2f}  {m.method:<14} {m.evidence}")
    typer.echo(f"Seniority: {level}")


@roles_app.command("stats")
def roles_stats() -> None:
    """How many jobs each role family holds."""
    st = services().taxonomy.stats()
    typer.echo(
        f"Taxonomy v{st.version}: {st.classified} of {st.jobs} jobs classified, "
        f"{st.mapped} in at least one family."
    )
    for slug, n in st.families:
        typer.echo(f"  {slug:<22} {n}")


# ---------------------------------------------------------------- resume

resume_app = typer.Typer(
    help="Your resumes: check one, store it encrypted, and see what was read from it.",
    no_args_is_help=True,
)
app.add_typer(resume_app, name="resume")


@resume_app.command("check")
def resume_check(
    path: Annotated[Path, typer.Argument(help="A PDF, Word (.docx) or text file")],
    as_json: Annotated[bool, typer.Option("--json", help="Print the full extraction")] = False,
) -> None:
    """Show what JobRadar reads from a resume. Runs locally; stores and sends nothing."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        typer.secho(f"Cannot read {path}: {exc.strerror}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    try:
        text = resume_reader.read(data)
        result = resume_domain.extract(text.text, today=datetime.now(UTC).date())
    except resume_reader.ResumeRejected as exc:
        typer.secho(f"Not readable ({exc.reason}): {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    except ValueError:
        typer.secho("Too little text could be read.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    if as_json:
        typer.echo(json.dumps(result.to_json(), indent=2, default=str))
        return
    pages = f", {text.page_count} page(s)" if text.page_count else ""
    typer.echo(f"Read {len(text.text)} characters ({text.mime_type}{pages}).")
    total = result.total_experience_months
    if total:
        typer.echo(f"Experience: {total.value // 12} y {total.value % 12} m "
                   f"(confidence {total.confidence:.2f})")  # fmt: skip
    for e in result.experience:
        end = "present" if e["current"] else e["end"]
        flag = " [internship, not counted]" if e["internship"] else ""
        typer.echo(f"  {e['start']} to {end}  {e['title'] or '?'} at {e['employer'] or '?'}"
                   f"  ({e['confidence']:.2f}){flag}")  # fmt: skip
    for g in result.gaps:
        typer.echo(f"  gap {g['from']} to {g['to']}")
    primary = [s.skill for s in result.skills if s.tier == "primary"]
    secondary = [s.skill for s in result.skills if s.tier == "secondary"]
    typer.echo(f"Primary skills: {', '.join(primary) or '-'}")
    typer.echo(f"Other skills: {', '.join(secondary) or '-'}")
    lead = result.leadership_level
    team = (
        f", team of up to {result.team_size_managed_max.value}"
        if result.team_size_managed_max
        else ""
    )
    typer.echo(f"Leadership: {lead.value}{team}")
    for ed in result.education:
        typer.echo(f"Education: {ed.degree}, {ed.institution or '?'} {ed.end_year or ''}".rstrip())
    for c in result.certifications:
        typer.echo(f"Certification: {c.value}")
    if result.personal_data_found:
        typer.echo("Personal data seen and left out: " + ", ".join(result.personal_data_found))
    for w in result.warnings:
        typer.secho(f"Warning: {w}", fg=typer.colors.YELLOW)


def _resume_line(v: ResumeView) -> str:
    star = "*" if v.is_primary else " "
    ext = v.extraction or {}
    facts = (
        f"{ext.get('experience_entries', 0)} roles, {ext.get('skills', 0)} skills"
        if ext
        else "not read"
    )
    return f"{star} {v.id}  {v.label[:40]:<40} {v.status:<10} {facts}"


@resume_app.command("add")
def resume_add(
    path: Annotated[Path, typer.Argument(help="A PDF, Word (.docx) or text file")],
    label: Annotated[str | None, typer.Option(help="A name for it, e.g. 'Backend 2027'")] = None,
    primary: Annotated[bool, typer.Option("--primary", help="Make it the main resume")] = False,
) -> None:
    """Store a resume (encrypted) and read it. Nothing leaves this computer."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        typer.secho(f"Cannot read {path}: {exc.strerror}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    try:
        result = _ready().resumes.upload(
            ACTOR, data, file_name=path.name, label=label, make_primary=primary or None
        )
    except AppError as exc:
        _fail(exc)
    if result.duplicate:
        typer.echo("This file is already stored:")
    typer.echo(_resume_line(result.resume))


@resume_app.command("list")
def resume_list() -> None:
    """Stored resumes; * marks the main one."""
    items = _ready().resumes.list_resumes()
    if not items:
        typer.echo("No resumes stored. Add one with 'jobradar resume add FILE'.")
    for v in items:
        typer.echo(_resume_line(v))


@resume_app.command("show")
def resume_show(
    resume_id: str,
    as_json: Annotated[bool, typer.Option("--json", help="Print the full extraction")] = False,
) -> None:
    """What was read from a stored resume, with confidence and warnings."""
    try:
        ext = _ready().resumes.extraction(resume_id)
    except AppError as exc:
        _fail(exc)
    if as_json:
        typer.echo(json.dumps(ext, indent=2, default=str))
        return
    result = ext["result"]
    typer.echo(f"Read by {ext['extractor_version']}: {ext['status']}")
    total = result.get("total_experience_months") or {}
    if total:
        typer.echo(f"Experience: {total['value'] // 12} y {total['value'] % 12} m "
                   f"(confidence {total['confidence']:.2f})")  # fmt: skip
    for e in result.get("experience") or []:
        end = "present" if e["current"] else e["end"]
        typer.echo(f"  {e['start']} to {end}  {e['title'] or '?'} at {e['employer'] or '?'}")
    skills = [s["skill"] for s in result.get("skills") or []]
    typer.echo(f"Skills: {', '.join(skills) or '-'}")
    for key, conf in ext["field_confidence"].items():
        if conf.get("check"):
            typer.secho(f"Check this: {key}", fg=typer.colors.YELLOW)
    for w in ext["warnings"]:
        typer.secho(f"Warning: {w}", fg=typer.colors.YELLOW)


@resume_app.command("primary")
def resume_primary(resume_id: str) -> None:
    """Make a stored resume the main one."""
    try:
        v = _ready().resumes.set_primary(ACTOR, resume_id)
    except AppError as exc:
        _fail(exc)
    typer.echo(_resume_line(v))


@resume_app.command("reread")
def resume_reread(resume_id: str) -> None:
    """Read a stored resume again with the current extractor."""
    try:
        v = _ready().resumes.extract_again(ACTOR, resume_id)
    except AppError as exc:
        _fail(exc)
    typer.echo(_resume_line(v))


@resume_app.command("eval")
def resume_eval(
    provider: Annotated[
        str, typer.Option("--provider", help="none, or ollama (your local model)")
    ] = "none",
    limit: Annotated[int, typer.Option("--limit", min=1, help="Only the first N resumes")] = 60,
    dataset: Annotated[
        str, typer.Option("--set", help="golden (60, written with the reader) or heldout (40)")
    ] = "golden",
) -> None:
    """Score the resume reader on synthetic resumes, alone and with an AI model.
    Only synthetic resumes are read or sent; your own resume is never used."""
    if dataset not in resume_assist.DATASETS:
        typer.secho("--set must be golden or heldout", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    model: resume_assist.LlmProvider | None = None
    if provider == "ollama":
        s = get_settings()
        extra = frozenset(h.strip().lower() for h in s.llm_allowed_hosts.split(",") if h)
        try:
            model = OllamaClient(s.llm_base_url, s.llm_model, timeout_s=s.llm_timeout_s,
                                 allowed_hosts=extra)  # fmt: skip
        except ValueError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from None
    elif provider != "none":
        typer.secho("--provider must be none or ollama", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

    def tick(n: int, total: int) -> None:
        if model is not None:
            typer.echo(f"  {n}/{total}", err=True)

    ev = resume_assist.evaluate(model, limit=limit, progress=tick, dataset=dataset)

    def line(name: str, sc: resume_assist.Score) -> str:
        return (f"{name:<14} skill precision {sc.skill_precision:.3f}  "
                f"recall {sc.skill_recall:.3f}  F1 {sc.skill_f1:.3f}  "
                f"jobs found {sc.entry_recall:.3f}")  # fmt: skip

    typer.echo(f"Resumes: {ev.resumes}")
    typer.echo(line("Reader alone", ev.deterministic))
    if ev.assisted is not None:
        typer.echo(line(f"With {ev.provider}", ev.assisted))
        typer.echo(f"Model {ev.model}: {ev.failures} failed answers, "
                   f"{ev.input_tokens} tokens in, {ev.output_tokens} out")  # fmt: skip
        verdict = "worth switching on" if ev.worth_it else "not worth switching on"
        typer.echo(f"F1 gain {ev.gain:+.3f} (needs {resume_assist.MIN_GAIN:+.3f}): {verdict}")


@resume_app.command("delete")
def resume_delete(
    resume_id: str,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask for confirmation")] = False,
) -> None:
    """Delete a stored resume, its file and what was read from it."""
    if not yes and not typer.confirm(f"Delete resume {resume_id} and its file?"):
        raise typer.Exit(code=1)
    try:
        _ready().resumes.delete(ACTOR, resume_id)
    except AppError as exc:
        _fail(exc)
    typer.echo("Deleted.")


# ---------------------------------------------------------------- career profile

career_app = typer.Typer(
    help="Your career profile: skills, jobs and education used for matching.",
    no_args_is_help=True,
)
app.add_typer(career_app, name="career")


def _mark(item: dict[str, object]) -> str:
    if item.get("verified"):
        return "✓"
    conf = item.get("confidence")
    return "?" if conf is None or float(str(conf)) < 0.7 else "~"


@career_app.command("show")
def career_show() -> None:
    """The profile. ✓ verified, ~ read from a resume, ? check this."""
    p = _ready().career.profile()
    typer.echo(f"Career profile v{p['version']} ({p['status']})")
    for name, f in p["fields"].items():
        if f["value"] is not None:
            typer.echo(f"  {_mark(f)} {name}: {f['value']}")
    for s in p["skills"]:
        years = f", {s['years']} y" if s["years"] is not None else ""
        typer.echo(f"  {_mark(s)} skill {s['raw_name']} ({s['tier']}{years})  {s['id']}")
    for e in p["experience"]:
        end = "present" if e["is_current"] else (e["end_month"] or "?")[:7]
        typer.echo(f"  {_mark(e)} job {(e['start_month'] or '?')[:7]} to {end}: "
                   f"{e['title'] or '?'} at {e['employer_name'] or '?'}  {e['id']}")  # fmt: skip
    for e in p["education"]:
        typer.echo(f"  {_mark(e)} education {e['degree'] or '?'}, {e['institution'] or '?'}")
    for c in p["certifications"]:
        typer.echo(f"  {_mark(c)} certification {c['name']}")


@career_app.command("from-resume")
def career_from_resume(
    resume_id: Annotated[str | None, typer.Argument(help="Default: your main resume")] = None,
) -> None:
    """Fill the profile from a stored resume. Never overwrites what you entered."""
    try:
        r = _ready().career.apply_resume(ACTOR, resume_id)
    except AppError as exc:
        _fail(exc)
    for section, labels in r.added.items():
        typer.echo(f"Added {len(labels)} {section}: {', '.join(labels)[:300]}")
    for section, labels in r.updated.items():
        typer.echo(f"Refreshed {len(labels)} {section}")
    for section, labels in r.dropped.items():
        typer.echo(f"Removed {len(labels)} earlier readings of this resume ({section}): "
                   f"{', '.join(labels)[:300]}")  # fmt: skip
    if r.header:
        typer.echo(f"Filled: {', '.join(r.header)}")
    typer.echo(f"Kept {r.kept} items you entered, confirmed or removed. Profile v{r.version}.")


@career_app.command("add-skill")
def career_add_skill(
    name: str,
    primary: Annotated[bool, typer.Option("--primary", help="A main skill")] = False,
    years: Annotated[float | None, typer.Option(help="Years of use")] = None,
) -> None:
    """Add a skill you have."""
    try:
        s = _ready().career.add_skill(
            ACTOR, name, tier="primary" if primary else "secondary", years=years
        )
    except AppError as exc:
        _fail(exc)
    typer.echo(f"Added {s['raw_name']} ({s['tier']}).")


@career_app.command("remove")
def career_remove(
    section: Annotated[str, typer.Argument(help="skills, experience, education, ...")],
    item_id: str,
) -> None:
    """Remove an item. A later resume will not add it again."""
    try:
        _ready().career.remove(ACTOR, section, item_id)
    except AppError as exc:
        _fail(exc)
    typer.echo("Removed.")


@career_app.command("confirm-skills")
def career_confirm_skills() -> None:
    """Confirm every skill read from your resume with confidence 0.7 or more."""
    done = _ready().career.review_skills(ACTOR, confirm_high_confidence=True)
    typer.echo(f"Confirmed {done['confirmed']} skills.")


@career_app.command("confirm")
def career_confirm() -> None:
    """Mark the profile reviewed and confirmed."""
    try:
        p = _ready().career.confirm(ACTOR)
    except AppError as exc:
        _fail(exc)
    typer.echo(f"Profile confirmed (v{p['version']}).")


@career_app.command("history")
def career_history() -> None:
    """Profile versions, newest first."""
    for h in _ready().career.history():
        typer.echo(f"v{h['version']:<4} {_dt(h['created_at'])}  {h['note'] or ''}")


@career_app.command("roles")
def career_roles(
    suggest: Annotated[bool, typer.Option("--suggest", help="Re-run suggestions first")] = False,
) -> None:
    """Your role families: suggested, approved and rejected, with reasons."""
    svc = _ready().roles
    items = svc.suggest(ACTOR) if suggest else svc.list_roles()
    if not items:
        typer.echo("No role families yet. Try 'jobradar career roles --suggest'.")
    for r in items:
        score = f"{r['suggestion_score']:.0f}" if r["suggestion_score"] is not None else "-"
        typer.echo(f"{r['state']:<9} {score:>3}  {r['role_family']['name']:<28} {r['id']}")
        for reason in r["reasons"]:
            typer.echo(f"      {reason['text']}")
        for caution in r["cautions"]:
            typer.secho(f"      ! {caution}", fg=typer.colors.YELLOW)


@career_app.command("role")
def career_role(
    family_or_id: Annotated[str, typer.Argument(help="A family slug to add, or a role id")],
    state: Annotated[str | None, typer.Option(help="approved, rejected or suggested")] = None,
    priority: Annotated[int | None, typer.Option(help="1 = first")] = None,
) -> None:
    """Add a role family (by slug), or approve/reject/prioritise one (by id)."""
    svc = _ready().roles
    try:
        uuid.UUID(family_or_id)
    except ValueError:
        try:
            r = svc.add(ACTOR, family_or_id)
        except AppError as exc:
            _fail(exc)
    else:
        try:
            r = svc.update(ACTOR, family_or_id, state=state, priority=priority)
        except AppError as exc:
            _fail(exc)
    typer.echo(f"{r['role_family']['name']}: {r['state']}")


@career_app.command("strategy")
def career_strategy() -> None:
    """What makes a job a candidate for each approved family."""
    items = _ready().roles.strategies()
    if not items:
        typer.echo("Approve a role family first ('jobradar career roles').")
    for s in items:
        typer.echo(f"{s['name']}")
        for key in ("primary_titles", "alternative_titles", "skill_keywords",
                    "framework_keywords", "seniority_variants", "excluded_titles"):  # fmt: skip
            typer.echo(f"  {key.replace('_', ' ')}: {', '.join(s[key][:12]) or '-'}")


# ---------------------------------------------------------------- matching (M3.4b)

match_app = typer.Typer(
    help="Per-user matching, kept beside today's scores until the switch-over.",
    no_args_is_help=True,
)
app.add_typer(match_app, name="match")


@match_app.command("run")
def match_run() -> None:
    """Match your profile against every open job and store the results (nothing visible)."""
    r = services().matching.run()
    if not r.jobs:
        typer.echo("No open jobs to match.")
        return
    elig = ", ".join(f"{k} {v}" for k, v in sorted(r.eligibility.items()))
    bands = ", ".join(f"{k} {v}" for k, v in sorted(r.bands.items()))
    typer.echo(f"Matched {r.jobs} jobs ({r.written} new or changed). Eligibility: {elig}.")
    typer.echo(f"Bands: {bands}.")


@match_app.command("show")
def match_show(job_id: str) -> None:
    """The stored match of one job with its reasons."""
    try:
        jid = uuid.UUID(job_id)
    except ValueError:
        typer.secho("Not a job id.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from None
    view = services().matching.show(jid)
    if view is None:
        typer.echo("No match stored for this job yet: run `jobradar match run`.")
        return
    rel = "unknown" if view["relevance"] is None else f"{view['relevance']:g}"
    typer.echo(f"{view['band'].title()} match ({rel}, {round(view['coverage'] * 100)}% of the "
               f"evidence known), {view['eligibility'].replace('_', ' ')}; "
               f"fit {view['preference_fit']:g}, rank {view['rank_score']:g}")  # fmt: skip
    for line in view["explanation"]:
        typer.echo(f"  - {line}")


@match_app.command("review")
def match_review(
    n: Annotated[int, typer.Option(min=1, max=200, help="How many jobs on each side")] = 25,
    out: Annotated[
        Path | None, typer.Option(help="Also write the lists as Markdown to this file")
    ] = None,
) -> None:
    """The top jobs by the new matching and by today's scores, side by side, to judge."""
    lists = services().matching.review(n)
    lines: list[str] = []
    both = {i["job_id"] for i in lists["new"]} & {i["job_id"] for i in lists["today"]}
    for side, heading in (("new", "Top by the new matching"), ("today", "Top by today's scores")):
        lines += [f"## {heading}", ""]
        if not lists[side]:
            lines += ["(none: run `jobradar match run` first)", ""]
            continue
        for k, i in enumerate(lists[side], 1):
            mark = " (in both)" if i["job_id"] in both else ""
            lines.append(
                f"{k}. **{i['title']}**, {i['company']}{mark}: new {i['new']['eligibility']}, "
                f"{i['new']['band']} ({i['new']['rank']:g}); today {i['today']['eligibility']}, "
                f"{i['today']['band']} ({i['today']['priority']:g}). `{i['job_id'][:8]}`"
            )
            lines += [f"   - {w}" for w in i["why"]]
        lines.append("")
    text = "\n".join(lines)
    typer.echo(text)
    if out is not None:
        out.write_text(text + "\n", encoding="utf-8")
        typer.echo(f"Written to {out}")


@match_app.command("compare")
def match_compare(
    record: Annotated[
        bool, typer.Option(help="Append the result to data/shadow/match_compare.jsonl")
    ] = False,
    history: Annotated[bool, typer.Option(help="Show the recorded comparisons")] = False,
) -> None:
    """Compare the new matches with today's scores (run `match run` first)."""
    svc = services().matching
    if history:
        rows = svc.history()
        if not rows:
            typer.echo("No comparisons recorded yet.")
        for row in rows:
            typer.echo(f"{row['at'][:16]}  jobs={row['jobs']:<6} "
                       f"eligibility={row['eligibility_agreement']} bands={row['band_agreement']} "
                       f"top={row['top_overlap']} spearman={row['spearman']}")  # fmt: skip
        return
    report = svc.compare(record=record)
    if not report.jobs:
        typer.echo("No new matches stored yet: run `jobradar match run`.")
        return
    typer.echo(f"Jobs {report.jobs}: eligibility agrees on {report.eligibility_agreement:.0%}, "
               f"bands on {report.band_agreement:.0%}; top-50 overlap "
               f"{report.top_overlap if report.top_overlap is not None else 'n/a'}; "
               f"Spearman {report.spearman if report.spearman is not None else 'n/a'}")  # fmt: skip
    typer.echo("Eligibility (today → new):")
    for pair, n in sorted(report.eligibility.items(), key=lambda p: -p[1]):
        typer.echo(f"  {pair:<36} {n}")
    typer.echo("Bands (today → new):")
    for pair, n in sorted(report.bands.items(), key=lambda p: -p[1]):
        typer.echo(f"  {pair:<36} {n}")
