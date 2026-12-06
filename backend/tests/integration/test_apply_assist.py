"""Apply assist (Phase 8) against real PostgreSQL, with a fake browser and with a real
headless Chromium that is served fixture pages (no network)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.apply_assist import ApplyAssistService
from jobradar.application.errors import ConflictError, ValidationFailedError
from jobradar.application.materials import MaterialsService
from jobradar.application.preferences import PreferenceService
from jobradar.domain.apply_assist import FillPlan
from jobradar.infrastructure.browser.apply_browser import FillOutcome, PlaywrightApplyBrowser
from jobradar.infrastructure.db.models import ApplyAssistRun, AuditEvent, Job
from jobradar.infrastructure.db.session import transaction
from tests.integration.helpers import ACTOR
from tests.integration.test_materials import add_job, ready

# A personal-edition feature (EDITIONS.md): runs as self_hosted in every CI leg.
pytestmark = [pytest.mark.integration, pytest.mark.personal]
FIXTURES = Path(__file__).parents[1] / "fixtures" / "apply"
LEVER = "https://jobs.lever.co/acme/1111"


class FakeBrowser:
    def __init__(self, outcome: FillOutcome, hold: threading.Event | None = None) -> None:
        self.outcome = outcome
        self.hold = hold
        self.plans: list[FillPlan] = []

    def run(
        self,
        plan: FillPlan,
        screenshot: Path,
        *,
        on_ready: Callable[[Any], None],
        stop: threading.Event,
        hold_s: float,
    ) -> FillOutcome:
        self.plans.append(plan)
        if self.outcome.status == "failed":
            return self.outcome
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        screenshot.write_bytes(b"\x89PNG fake")
        self.outcome.screenshot = screenshot
        on_ready(self.outcome)
        if self.hold is not None:
            self.hold.wait(5)
        return FillOutcome(
            "closed",
            self.outcome.filled,
            self.outcome.left_for_you,
            "The window was closed.",
            "https://jobs.lever.co/acme/1111/thanks",
        )


class Setup:
    def __init__(self, sessions: sessionmaker[Session], tmp_path: Path) -> None:
        self.sessions = sessions
        self.materials: MaterialsService = ready(sessions, tmp_path)
        self.prefs = PreferenceService(sessions)
        self.data = tmp_path / "data"
        self.sent: list[tuple[str, str]] = []
        self.files: list[str] = []
        self.job = add_job(sessions)
        with transaction(sessions) as s:
            s.execute(update(Job).where(Job.id == self.job).values(apply_url=LEVER))

    def service(self, browser: Any) -> ApplyAssistService:
        return ApplyAssistService(
            self.sessions,
            self.data,
            self.prefs,
            lambda: browser,
            notify=lambda key, text: self.sent.append((key, text)),
            notify_file=lambda key, path, *_: self.files.append(path),
        )

    def enable(self) -> None:
        self.prefs.set_value(ACTOR, "apply_assist.enabled", "true")

    def reviewed_resume(self) -> str:
        m = self.materials.generate(ACTOR, self.job, "resume_in", tailor=False)
        self.materials.mark_reviewed(ACTOR, m.id)
        return m.id


@pytest.fixture
def setup(sessions: sessionmaker[Session], tmp_path: Path) -> Setup:
    return Setup(sessions, tmp_path)


def test_off_by_default(setup: Setup) -> None:
    svc = setup.service(FakeBrowser(FillOutcome("ready")))
    assert setup.prefs.current().prefs.apply_assist.enabled is False
    assert svc.readiness(setup.job).enabled is False
    with pytest.raises(ValidationFailedError, match="apply assist is off"):
        svc.start(ACTOR, setup.job, background=False)


def test_needs_a_reviewed_resume(setup: Setup) -> None:
    setup.enable()
    svc = setup.service(FakeBrowser(FillOutcome("ready")))
    m = setup.materials.generate(ACTOR, setup.job, "resume_in", tailor=False)
    with pytest.raises(ValidationFailedError, match="reviewed"):
        svc.start(ACTOR, setup.job, background=False)
    with pytest.raises(ValidationFailedError, match="not a reviewed"):
        svc.start(ACTOR, setup.job, m.id, background=False)
    assert svc.readiness(setup.job).resumes == []
    setup.materials.mark_reviewed(ACTOR, m.id)
    assert svc.readiness(setup.job).resumes == [m.id]
    setup.materials.mark_reviewed(ACTOR, m.id, reviewed=False)
    assert svc.readiness(setup.job).resumes == []


def test_refuses_sites_whose_terms_forbid_automation(setup: Setup) -> None:
    setup.enable()
    setup.reviewed_resume()
    with transaction(setup.sessions) as s:
        s.execute(
            update(Job)
            .where(Job.id == setup.job)
            .values(apply_url="https://www.linkedin.com/jobs/view/1")
        )
    svc = setup.service(FakeBrowser(FillOutcome("ready")))
    r = svc.readiness(setup.job)
    assert not r.allowed and r.reason and "LinkedIn" in r.reason
    with pytest.raises(ValidationFailedError, match="LinkedIn"):
        svc.start(ACTOR, setup.job, background=False)


def test_only_the_owner_starts_it(setup: Setup) -> None:
    setup.enable()
    svc = setup.service(FakeBrowser(FillOutcome("ready")))
    with pytest.raises(ValidationFailedError, match="only the owner"):
        svc.start(Actor(ActorKind.SCHEDULER, "x"), setup.job, background=False)


def test_fills_waits_for_the_owner_and_records_everything(setup: Setup) -> None:
    setup.enable()
    resume = setup.reviewed_resume()
    browser = FakeBrowser(
        FillOutcome("ready", ["Full name", "Email", "Resume"], ["Phone"], "Check and submit.")
    )
    svc = setup.service(browser)
    view = svc.start(ACTOR, setup.job, background=False)
    assert view.status == "closed" and view.filled == ["Full name", "Email", "Resume"]
    assert view.has_screenshot and view.ready_at and view.finished_at
    assert view.resume_material_id == resume and view.ats == "lever"
    assert view.form_url == "https://jobs.lever.co/acme/1111/apply"
    # The uploaded copy is named for a recruiter, not with internal ids.
    plan = browser.plans[0]
    resume_field = next(f for f in plan.fields if f.key == "resume")
    assert Path(resume_field.value).name == "Asha-Example-Resume.docx"
    assert Path(resume_field.value).is_file()
    assert any("Nothing was submitted" in text for _, text in setup.sent)
    assert setup.files == [f"apply-assist/{view.id}.png"]
    assert svc.screenshot_path(view.id).read_bytes().startswith(b"\x89PNG")
    with setup.sessions() as s:
        actions = s.scalars(select(AuditEvent.action)).all()
        assert "apply_assist.started" in actions and "material.reviewed" in actions


def test_one_window_at_a_time_and_stop(setup: Setup) -> None:
    setup.enable()
    setup.reviewed_resume()
    hold = threading.Event()
    svc = setup.service(FakeBrowser(FillOutcome("ready", ["Email"], []), hold=hold))
    first = svc.start(ACTOR, setup.job)
    with pytest.raises(ConflictError):
        svc.start(ACTOR, setup.job)
    hold.set()
    stopped = svc.stop(ACTOR, first.id)
    assert stopped.status in ("closed", "ready")
    assert svc.get(first.id).status == "closed"


def test_failure_is_reported(setup: Setup) -> None:
    setup.enable()
    setup.reviewed_resume()
    svc = setup.service(FakeBrowser(FillOutcome("failed", note="could not open a browser")))
    view = svc.start(ACTOR, setup.job, background=False)
    assert view.status == "failed" and "browser" in (view.note or "")
    assert any("failed" in text for _, text in setup.sent)


def test_recover_closes_open_records(setup: Setup) -> None:
    with transaction(setup.sessions) as s:
        s.add(
            ApplyAssistRun(
                job_id=setup.job,
                ats="lever",
                form_url=LEVER,
                status="ready",
                actor_kind="web",
                filled=[],
                left_for_you=[],
            )
        )
    svc = setup.service(FakeBrowser(FillOutcome("ready")))
    assert svc.recover() == 1
    assert svc.recent()[0].status == "closed"


# ------------------------------------------------------- a real browser, no network


def _real_browser(tmp_path: Path, pages: dict[str, str], submitted: list[str]) -> Any:
    def serve(route: Any) -> None:
        url = route.request.url
        if route.request.method == "POST":
            submitted.append(url)
        for prefix, name in pages.items():
            if url.startswith(prefix):
                route.fulfill(
                    status=200,
                    content_type="text/html",
                    body=(FIXTURES / name).read_text(),
                )
                return
        route.fulfill(status=404, body="")

    return PlaywrightApplyBrowser(
        tmp_path / "profile", headless=True, channel=None, route_hook=serve
    )


def _launchable() -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as pw:
            pw.chromium.launch().close()
    except Exception:
        return False
    return True


needs_browser = pytest.mark.skipif(not _launchable(), reason="no Chromium for Playwright")


@needs_browser
def test_real_browser_fills_lever_and_never_submits(setup: Setup, tmp_path: Path) -> None:
    setup.enable()
    setup.prefs.set_value(ACTOR, "apply_assist.hold_minutes", "5")
    setup.reviewed_resume()
    submitted: list[str] = []
    browser = _real_browser(tmp_path, {"https://jobs.lever.co/": "lever.html"}, submitted)
    svc = setup.service(browser)
    first = svc.start(ACTOR, setup.job)
    for _ in range(100):
        if svc.get(first.id).status not in ("queued", "running"):
            break
        threading.Event().wait(0.2)
    view = svc.get(first.id)
    assert view.status == "ready", view.note
    assert set(view.filled) >= {
        "Resume",
        "Full name",
        "Email",
        "Phone",
        "Current location",
        "GitHub",
    }
    assert "press “Submit application” yourself" in (view.note or "")
    assert view.has_screenshot
    stopped = svc.stop(ACTOR, first.id)
    assert stopped.status == "closed" and stopped.note == "You stopped the assist."
    assert submitted == []  # the form was never sent


@needs_browser
def test_real_browser_stops_at_a_captcha(setup: Setup, tmp_path: Path) -> None:
    setup.enable()
    setup.reviewed_resume()
    with transaction(setup.sessions) as s:
        s.execute(
            update(Job)
            .where(Job.id == setup.job)
            .values(apply_url="https://boards.greenhouse.io/acme/jobs/1")
        )
    browser = _real_browser(
        tmp_path, {"https://boards.greenhouse.io/": "greenhouse_captcha.html"}, []
    )
    svc = setup.service(browser)
    first = svc.start(ACTOR, setup.job)
    for _ in range(100):
        if svc.get(first.id).status not in ("queued", "running"):
            break
        threading.Event().wait(0.2)
    view = svc.get(first.id)
    assert view.status == "needs_you" and "CAPTCHA" in (view.note or "")
    assert view.filled == []
    svc.stop(ACTOR, first.id)


@needs_browser
def test_real_browser_greenhouse_keeps_values_and_blocks_other_sites(
    setup: Setup, tmp_path: Path
) -> None:
    setup.enable()
    setup.reviewed_resume()
    with transaction(setup.sessions) as s:
        s.execute(
            update(Job)
            .where(Job.id == setup.job)
            .values(apply_url="https://boards.greenhouse.io/acme/jobs/1")
        )
    browser = _real_browser(tmp_path, {"https://boards.greenhouse.io/": "greenhouse.html"}, [])
    svc = setup.service(browser)
    first = svc.start(ACTOR, setup.job)
    for _ in range(100):
        if svc.get(first.id).status not in ("queued", "running"):
            break
        threading.Event().wait(0.2)
    view = svc.get(first.id)
    assert view.status == "ready", view.note
    assert {"First name", "Last name", "Email", "Resume"} <= set(view.filled)
    assert "Submit Application" in (view.note or "")
    svc.stop(ACTOR, first.id)
