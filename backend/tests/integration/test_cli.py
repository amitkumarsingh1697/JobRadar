"""CLI smoke tests: the thin interface really reaches the services and prints honest labels."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from jobradar import bootstrap
from jobradar.config.settings import Settings
from jobradar.interfaces.cli.main import app
from tests.integration.people import wants_jobs_in

pytestmark = pytest.mark.integration
runner = CliRunner()


@pytest.fixture
def cli(
    sessions: sessionmaker[Session],
    migrated: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[None]:
    bootstrap.services.cache_clear()
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data")  # type: ignore[arg-type]
    monkeypatch.setattr(bootstrap, "services", lambda: bootstrap.build_services(settings))
    monkeypatch.setattr(
        "jobradar.interfaces.cli.main.services", lambda: bootstrap.build_services(settings)
    )
    yield


def invoke(*args: str, input_text: str | None = None) -> str:
    result = runner.invoke(app, list(args), input=input_text)
    assert result.exit_code == 0, result.output
    return result.output


def test_sources_list(cli: None) -> None:
    out = invoke("sources", "list")
    assert "greenhouse  on" in out and "lever       off" in out


def test_fixture_run_is_labelled(cli: None, fixtures_dir: Path) -> None:
    out = invoke("run", "--fixtures", str(fixtures_dir))
    assert "FIXTURE RUN: recorded data, not live" in out and "SUCCEEDED" in out
    assert "lever       skipped" in out
    assert "FIXTURE" in invoke("runs", "list")
    assert invoke("jobs", "list").strip() == ""
    every = ("--eligibility", "eligible", "--eligibility", "uncertain", "--eligibility", "rejected")
    assert "FIXTURE Acme" in invoke("jobs", "list", "--include-fixtures", *every)


def test_companies_and_errors(cli: None) -> None:
    out = invoke("companies", "add", "Stripe", "--ats", "greenhouse", "--board", "stripe")
    assert "Stripe [approved]" in out and "greenhouse:stripe unverified" in out
    assert "greenhouse:stripe(unverified)" in invoke("companies", "list")
    bad = runner.invoke(app, ["companies", "add", "X", "--ats", "workday", "--board", "x"])
    assert bad.exit_code == 2 and "validation_failed" in bad.output
    lever = runner.invoke(app, ["sources", "enable", "lever"])
    assert lever.exit_code == 2 and "live probe" in lever.output
    missing = runner.invoke(app, ["runs", "show", "00000000-0000-0000-0000-000000000000"])
    assert missing.exit_code == 2 and "not_found" in missing.output


def test_run_show_and_disable(cli: None, fixtures_dir: Path) -> None:
    out = invoke("run", "--fixtures", str(fixtures_dir), "--source", "remotive")
    run_id = out.split()[1].rstrip(":")
    assert "remotive" in invoke("runs", "show", run_id)
    assert "remoteok disabled." in invoke("sources", "disable", "remoteok")


# ---------------------------------------------------------------- Phase 2 commands


def _job_id(out: str) -> str:
    return out.split()[1]


def test_prefs_commands(cli: None, tmp_path: Path) -> None:
    assert "Revision 0" in invoke("prefs", "show")
    assert "revision 1" in invoke("prefs", "set", "freshness.flag_days", "21")
    private = tmp_path / "prefs.yaml"
    private.write_text("compensation:\n  floor_inr_annual: 7350000\nprofile:\n  skills: [Java]\n")
    assert "revision 2" in invoke("prefs", "import", str(private))
    shown = invoke("prefs", "show")
    assert "7350000" not in shown and "1 skills" in shown  # values hidden on screen
    out = tmp_path / "export.yaml"
    invoke("prefs", "export", "--out", str(out))
    assert "floor_inr_annual: 7350000" in out.read_text()
    assert oct(out.stat().st_mode & 0o777) == "0o600"
    assert "r2" in invoke("prefs", "history")
    bad = runner.invoke(app, ["prefs", "set", "freshness.flag_days", "999"])
    assert bad.exit_code == 2 and "validation_failed" in bad.output
    missing = runner.invoke(app, ["prefs", "import", str(tmp_path / "nope.yaml")])
    assert missing.exit_code == 2 and "Cannot read" in missing.output


def test_intake_explain_status_export_report(cli: None, fixtures_dir: Path, tmp_path: Path) -> None:
    wants_jobs_in(bootstrap.services(), "IN")
    added = invoke(
        "intake",
        "text",
        "--title",
        "Senior Java Engineer",
        "--company",
        "Acme",
        "--location",
        "Noida",
        input_text="Hybrid role in Noida. 7+ years of experience with Java and Spring Boot.",
    )
    assert "added via pasted-text" in added
    jid = _job_id(added)
    explain = invoke("jobs", "explain", jid)
    assert "Eligibility: ELIGIBLE" in explain and "location tier: 3" in explain
    assert (
        "Match score:" in explain
        and "Fitness:" in explain
        and "Priority:" in explain
        and "Confidence:" in explain
    )
    assert "applied" in invoke("jobs", "status", jid, "applied", "--note", "via referral")
    assert "unchanged" in invoke("jobs", "status", jid, "applied")
    assert "applied" in invoke("applications", "list")
    assert "via referral" in invoke("applications", "show", jid)
    bad = runner.invoke(app, ["jobs", "status", jid, "hired"])
    assert bad.exit_code == 2 and "unknown status" in bad.output
    assert "Acme" in invoke("jobs", "list", "--eligibility", "eligible")
    exported = invoke("export", "--format", "csv")
    assert "1 jobs" in exported and (tmp_path / "data" / "exports").exists()
    run_out = invoke("run", "--fixtures", str(fixtures_dir))
    assert "eligibility  succeeded" in run_out and "export       succeeded" in run_out
    run_id = run_out.split()[1].rstrip(":")
    report = invoke("runs", "report", run_id)
    assert "## Eligibility" in report and "FIXTURE run" in report
    refused = runner.invoke(app, ["intake", "url", "https://www.linkedin.com/jobs/view/1"])
    assert refused.exit_code == 2 and "intake_refused" in refused.output
    assert "Re-evaluated" in invoke("jobs", "reevaluate")


def test_discover_commands(cli: None) -> None:
    out = invoke("discover", "add", "https://jobs.lever.co/initech", "--name", "Initech")
    assert "Initech [discovered_low]" in out
    out = invoke("discover", "run", "--no-websites", "--no-wikidata", "--max-probes", "0")
    assert "SUCCEEDED" in out and "harvest" in out and "probe" in out
    assert "No companies with status suggested." in invoke("discover", "list")
    listed = invoke("discover", "list", "--status", "discovered_low")
    company_id = listed.split("id=")[1].split()[0]
    shown = invoke("discover", "show", company_id)
    assert "board lever:initech" in shown and "hiring trend: not enough history" in shown
    assert "Initech is now watch." in invoke("discover", "approve", company_id, "--as", "watch")
    result = runner.invoke(app, ["discover", "reject", company_id, "--reason", "because"])
    assert result.exit_code == 2 and "reason must be one of" in result.output
    assert "No possible duplicates" in invoke("discover", "merges")
    assert "harvest" in invoke("discover", "runs")


def test_profile_and_materials_commands(
    cli: None, tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    from tests.integration.test_materials import PROFILE, add_job

    file = tmp_path / "profile.yaml"
    file.write_text(PROFILE)
    out = invoke("profile", "import", str(file))
    assert "Stored profile revision 1 as a draft" in out and "jobradar profile approve 1" in out
    assert "No change" in invoke("profile", "import", str(file))
    assert "Profile revision 1 is approved" in invoke("profile", "approve", "1")
    show = invoke("profile", "show")
    assert "approved" in show and "asha@example.org" not in show and "+91" not in show
    job = add_job(sessions)
    out = invoke("materials", "generate", job, "--no-llm")
    assert out.count("VALID") == 3 and "JD keywords covered" in out
    assert "(cached)" in invoke("materials", "generate", job, "--no-llm", "--kind", "resume_us")
    assert len(invoke("materials", "list").strip().splitlines()) == 3
    bad = runner.invoke(app, ["materials", "generate", job, "--kind", "poem"])
    assert bad.exit_code == 2 and "kind must be" in bad.output
    out = invoke("materials", "eval", "--top", "1", "--no-llm", "--kind", "cover_letter")
    assert "Totals: " in out and "valid=1" in out


def test_schedule_commands(cli: None) -> None:
    out = invoke("schedules", "add", "Morning search", "daily_9am")
    assert "0 9 * * *" in out and "Asia/Kolkata" in out
    sid = out.split()[0]
    assert "Morning search" in invoke("schedules", "list")
    assert "off" in invoke("schedules", "pause", sid)
    assert "on " in invoke("schedules", "resume", sid)
    assert "0 18 * * *" in invoke("schedules", "set", sid, "--cron", "0 18 * * *")
    assert len(invoke("schedules", "preview", "twice_daily").strip().splitlines()) == 5
    assert "Deleted." in invoke("schedules", "delete", sid)
    bad = runner.invoke(app, ["schedules", "add", "x", "* * * * *"])
    assert bad.exit_code != 0 and "30 minutes" in bad.output


def test_service_install_refuses_off_macos(cli: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from jobradar.interfaces.cli import launchd

    monkeypatch.setattr(launchd.sys, "platform", "linux")
    result = runner.invoke(app, ["service", "install"])
    assert result.exit_code == 1 and "macOS" in result.output
    assert "only available on macOS" in invoke("service", "status")


def test_launchd_plist_runs_the_server_from_the_backend_folder(tmp_path: Path) -> None:
    from jobradar.interfaces.cli import launchd

    plist = launchd.build_plist(tmp_path, "/opt/homebrew/bin/uv")
    assert plist["ProgramArguments"] == [
        "/opt/homebrew/bin/uv",
        "run",
        "--project",
        str(tmp_path),
        "jobradar",
        "api",
    ]
    assert plist["WorkingDirectory"] == str(tmp_path)
    assert plist["RunAtLoad"] is True and plist["KeepAlive"] is True
    assert plist["StandardOutPath"] == str(tmp_path / "data" / "server.log")
    env = plist["EnvironmentVariables"]
    assert isinstance(env, dict) and "JR_DATABASE_URL" not in env  # secrets stay in .env


def test_secrets_and_telegram_commands(cli: None, tmp_path: Path) -> None:
    out = invoke("secrets", "init")
    assert "Created" in out and str(tmp_path) in out
    assert "already exists" in invoke("secrets", "init")
    assert "not_configured" in invoke("telegram", "status")
    bad = runner.invoke(app, ["telegram", "set-token"], input="not-a-token\n")
    assert bad.exit_code != 0 and "BotFather" in bad.output
    assert "not-a-token" not in bad.output.replace("Bot token from @BotFather: \n", "")
    assert "Nobody was linked" in invoke("telegram", "unlink")
    test = runner.invoke(app, ["telegram", "test"])
    assert test.exit_code == 1 and "pair" in test.output
    assert "Bot:" in invoke("telegram", "disconnect")


# ------------------------------------------------------------------ configuration


def test_config_check_passes_on_self_hosted_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    from jobradar.config import settings as config

    config.get_settings.cache_clear()
    monkeypatch.setenv("JR_MODE", "self_hosted")
    monkeypatch.setenv("JR_ENV", "development")
    monkeypatch.delenv("JR_LOG_LEVEL", raising=False)
    try:
        out = invoke("config", "check")
    finally:
        config.get_settings.cache_clear()
    assert "Mode self_hosted, environment development." in out
    assert "Configuration is valid." in out


def test_saas_mode_is_refused_by_config_check_and_api(monkeypatch: pytest.MonkeyPatch) -> None:
    """SaaS mode must not start a single-owner server by accident (PRD-MODE-002)."""
    from jobradar.config import settings as config

    config.get_settings.cache_clear()
    monkeypatch.setenv("JR_MODE", "saas")
    monkeypatch.setenv("JR_ENV", "development")
    monkeypatch.setenv("JR_LLM_ENABLED", "false")
    try:
        check = runner.invoke(app, ["config", "check"])
        api = runner.invoke(app, ["api", "--no-scheduler", "--no-telegram"])
    finally:
        config.get_settings.cache_clear()
    assert check.exit_code == 1 and "JR_MODE: SaaS mode is not available yet" in check.output
    assert api.exit_code == 2 and "Not starting" in api.output


@pytest.mark.personal
def test_prefs_where_location_search_employer(cli: None) -> None:
    out = invoke("prefs", "where")
    assert "No locations yet" in out
    assert "1 preferred locations" in invoke("prefs", "location", "IN")
    invoke("prefs", "location", "IN", "--city", "Pune", "--priority", "2",
           "--arrangements", "hybrid,onsite")  # fmt: skip
    invoke("prefs", "search", "min_relevance", "65")
    invoke("prefs", "search", "remote_mode", "remote_preferred")
    out = invoke("prefs", "where")
    assert "P2 Pune, IN" in out and "hybrid/onsite" in out and "min relevance 65" in out
    assert "salary floor" in out and "remote_preferred" in out
    out = invoke("prefs", "location", "IN", "--city", "pune", "--remove")
    assert "1 preferred locations" in out
    bad = runner.invoke(app, ["prefs", "search", "min_relevance", "500"])
    assert bad.exit_code != 0
    bad = runner.invoke(app, ["prefs", "employer", "Nobody Inc", "follow"])
    assert bad.exit_code != 0


@pytest.mark.personal
def test_match_commands_without_jobs(cli: None) -> None:
    assert "No open jobs to match" in invoke("match", "run")
    assert "run `jobradar match run`" in invoke("match", "compare")
    assert "No comparisons recorded yet" in invoke("match", "compare", "--history")
    assert "(none: run `jobradar match run` first)" in invoke("match", "review", "--n", "5")
    assert "No match stored" in invoke("match", "show", "00000000-0000-0000-0000-000000000001")
    assert runner.invoke(app, ["match", "show", "nope"]).exit_code == 2


def test_ai_status_and_switch(cli: None) -> None:  # JR-P2-05
    assert "In use:" in invoke("ai", "status")
    refused = runner.invoke(app, ["ai", "use", "claude"])
    assert refused.exit_code == 2 and "Add a key" in refused.output
    assert "In use:" in invoke("ai", "use", "local")


def test_own_feeds(cli: None) -> None:  # JR-P2-08
    assert "manual: linkedin.com" in invoke("feeds", "check", "https://www.linkedin.com/jobs")
    refused = runner.invoke(app, ["feeds", "add", "https://www.naukri.com/x"])
    assert refused.exit_code == 2 and "alert emails" in refused.output
    assert invoke("feeds", "list").strip() == ""
    gone = runner.invoke(app, ["feeds", "remove", "00000000-0000-0000-0000-000000000001"])
    assert gone.exit_code == 2 and "not_found" in gone.output
