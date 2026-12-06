"""Build a realistic, entirely synthetic self-hosted JobRadar database (EB-002, PRD-MODE-003).

The v2 migrations (0011+) must be rehearsed on data shaped like a real personal install
before they touch the owner's Mac. This builder produces that shape by driving the
*real* application services (catalog, pipeline, tracker, intake, preferences,
schedules) against generated source responses served by an in-memory HTTP transport.
Nothing leaves the process, and every name, company and URL is invented:

* companies are "Synthetic Co 0001" … on ``*.example`` domains (RFC 2606),
* jobs are generated from fixed role, location, salary and skill pools,
* applications and notes are generic.

The data is not labelled ``is_fixture`` on purpose: the migrations must be tested on
rows that look like live data. That is why the builder only writes to a database whose
name contains ``test``, ``fixture`` or ``synthetic``, and only when it holds no jobs.

Usage (from ``backend/``)::

    uv run python -m tests.fixtures.synthetic_instance \\
        --database-url postgresql+psycopg://jobradar:pw@localhost:5432/jobradar_fixture \\
        --jobs 20000

Then dump it with ``pg_dump -Fc`` for the migration rehearsal (TC-MIG-01). The output is
deterministic for a given ``--seed`` apart from timestamps and generated ids.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.catalog import CatalogService
from jobradar.application.evaluation import EvaluationService
from jobradar.application.intake import IntakeService
from jobradar.application.preferences import PreferenceService
from jobradar.application.runs import RunService
from jobradar.application.schedules import ScheduleService
from jobradar.application.sources import SourceService
from jobradar.application.tracker import TrackerService
from jobradar.infrastructure.db.models import CompanyBoard, Job
from jobradar.infrastructure.db.session import session_factory
from jobradar.infrastructure.net.safe_fetch import HostRateLimiter, SafeFetcher
from jobradar.infrastructure.sources.registry import all_adapters

ACTOR = Actor.cli()
SAFE_DB_MARKERS = ("test", "fixture", "synthetic")
JOBS_PER_BOARD = 50
PUBLIC_IP = "93.184.215.14"  # the fake resolver's answer; no request leaves the process

ROLES = [
    ("Backend Engineer", ["Java", "Spring Boot", "Kafka", "PostgreSQL"]),
    ("Java Developer", ["Java", "Spring", "Hibernate", "MySQL"]),
    ("Full Stack Engineer", ["Java", "React", "TypeScript", "AWS"]),
    ("Software Engineer", ["Python", "Go", "Kubernetes", "gRPC"]),
    ("Platform Engineer", ["Kubernetes", "Terraform", "AWS", "Go"]),
    ("Engineering Manager", ["People management", "Java", "Microservices"]),
    ("Technical Lead", ["Java", "System design", "Microservices", "AWS"]),
    ("Staff Engineer", ["Distributed systems", "Java", "Architecture"]),
    ("Principal Engineer", ["Architecture", "Distributed systems", "Scala"]),
    ("Machine Learning Engineer", ["Python", "PyTorch", "MLOps"]),
    ("AI Engineer", ["Python", "LLMs", "RAG", "Agents"]),
    ("Data Engineer", ["Spark", "Airflow", "SQL", "Python"]),
    ("Site Reliability Engineer", ["Linux", "Prometheus", "Kubernetes"]),
    ("Frontend Engineer", ["React", "TypeScript", "CSS"]),
    ("Mobile Engineer", ["Kotlin", "Swift", "Android", "iOS"]),
    ("Product Manager", ["Roadmaps", "Analytics"]),
    ("Account Executive", ["Sales", "CRM"]),
    ("Recruiter", ["Sourcing", "Interviewing"]),
]
LEVELS = ["", "Senior ", "Sr. ", "Lead ", "Junior ", "Associate ", ""]
LOCATIONS = [
    "Bengaluru, India", "Remote - India", "Hyderabad, India", "Pune, India (Hybrid)",
    "Gurugram, India", "Noida, India", "Remote", "Remote - US", "New York, NY",
    "San Francisco, CA", "Berlin, Germany", "Munich, Germany", "London, United Kingdom",
    "Amsterdam, Netherlands", "Zurich, Switzerland", "Dublin, Ireland", "Toronto, Canada",
    "Sydney, Australia", "Singapore", "Stockholm, Sweden", "Remote - EMEA", "",
]  # fmt: skip
SALARIES = [
    "", "", "", "", "₹40,00,000 - ₹60,00,000 per year", "$150,000 - $190,000 per year",
    "€85,000 - €100,000", "£70k-£90k", "$80/hour", "CHF 140,000",
]  # fmt: skip
STATUS_PATHS = [
    ["shortlisted"],
    ["shortlisted", "applied"],
    ["applied", "assessment"],
    ["applied", "interview"],
    ["applied", "interview", "offer"],
    ["applied", "rejected"],
    ["applied", "no_response"],
    ["shortlisted", "skipped"],
    ["applied", "withdrawn"],
]


@dataclass
class Summary:
    companies: int = 0
    runs: list[str] = field(default_factory=list)
    applications: int = 0
    manual_jobs: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    seconds: float = 0.0


class SyntheticWorld:
    """Generated boards and a remote feed; ``drop`` removes postings between runs."""

    def __init__(self, n_jobs: int, seed: int) -> None:
        self.rng = random.Random(seed)  # noqa: S311 (synthetic data, not security)
        n_boards = max(1, n_jobs // JOBS_PER_BOARD)
        self.boards: dict[str, list[dict[str, object]]] = {}
        next_id = 100_000
        for b in range(n_boards):
            token = f"synthetic{b:04d}"
            jobs = []
            for _ in range(min(JOBS_PER_BOARD, n_jobs - b * JOBS_PER_BOARD)):
                next_id += 1
                jobs.append(self._job(token, next_id))
            # a few requisitions posted twice on the same board (near-duplicates)
            for original in self.rng.sample(jobs, k=min(len(jobs), 1)):
                next_id += 1
                twin = dict(original, id=next_id, absolute_url=_url(token, next_id))
                jobs.append(twin)
            self.boards[token] = jobs
        self.feed = self._feed(max(10, n_jobs // 100))
        self.dropped: set[int] = set()

    def _job(self, token: str, job_id: int) -> dict[str, object]:
        role, skills = self.rng.choice(ROLES)
        title = f"{self.rng.choice(LEVELS)}{role}".strip()
        years = self.rng.choice([2, 3, 5, 6, 7, 8, 10, 12])
        salary = self.rng.choice(SALARIES)
        posted = datetime(2026, 11, 1, tzinfo=UTC) + timedelta(hours=self.rng.randint(0, 800))
        body = (
            f"<p>We are hiring a {title}.</p><ul><li>{years}+ years of experience</li>"
            f"<li>{', '.join(self.rng.sample(skills, k=min(3, len(skills))))}</li></ul>"
            + (f"<p>Compensation: {salary}</p>" if salary else "")
        )
        return {
            "id": job_id,
            "title": title,
            "updated_at": posted.isoformat(),
            "first_published": posted.isoformat(),
            "location": {"name": self.rng.choice(LOCATIONS)},
            "absolute_url": _url(token, job_id),
            "departments": [{"id": 1, "name": "Engineering"}],
            "content": body.replace("<", "&lt;").replace(">", "&gt;"),
        }

    def _feed(self, n: int) -> list[dict[str, object]]:
        items = []
        tokens = list(self.boards)
        for i in range(n):
            token = self.rng.choice(tokens)
            src = self.rng.choice(self.boards[token])
            # half of the feed repeats a board posting (cross-source duplicate)
            title = str(src["title"]) if i % 2 == 0 else f"Remote {self.rng.choice(ROLES)[0]}"
            items.append(
                {
                    "id": 9_000_000 + i,
                    "url": f"https://remotive.com/remote-jobs/software-dev/synthetic-{i}",
                    "title": title,
                    "company_name": _company(int(token.removeprefix("synthetic"))),
                    "category": "Software Development",
                    "tags": ["java"],
                    "job_type": "full_time",
                    "publication_date": "2026-11-20T10:00:00",
                    "candidate_required_location": self.rng.choice(["India", "Worldwide", "USA"]),
                    "salary": self.rng.choice(["", "$90k - $120k"]),
                    "description": "<p>Synthetic remote role.</p>",
                }
            )
        return items

    def drop(self, fraction: float) -> None:
        every = [int(str(j["id"])) for jobs in self.boards.values() for j in jobs]
        self.dropped |= set(self.rng.sample(every, k=int(len(every) * fraction)))

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        if host == "boards-api.greenhouse.io":
            token = request.url.path.split("/")[3]
            jobs = [j for j in self.boards.get(token, []) if j["id"] not in self.dropped]
            if token not in self.boards:
                return httpx.Response(404)
            body = json.dumps({"jobs": jobs, "meta": {"total": len(jobs)}})
            return httpx.Response(200, text=body, headers={"content-type": "application/json"})
        if host == "remotive.com":
            body = json.dumps({"job-count": len(self.feed), "jobs": self.feed})
            return httpx.Response(200, text=body, headers={"content-type": "application/json"})
        return httpx.Response(404)


def _company(index: int) -> str:
    return f"Synthetic Co {index:04d}"


def _url(token: str, job_id: int) -> str:
    return f"https://boards.greenhouse.io/{token}/jobs/{job_id}"


def _fetcher(world: SyntheticWorld):  # type: ignore[no-untyped-def]
    async def resolve(_host: str, _port: int) -> list[str]:
        return [PUBLIC_IP]

    async def no_sleep(_s: float) -> None:
        return None

    def factory() -> SafeFetcher:
        return SafeFetcher(
            user_agent="JobRadar synthetic fixture builder",
            resolver=resolve,
            transport=httpx.MockTransport(world.handler),
            rate_limiter=HostRateLimiter(min_interval_s=0),
            max_attempts=1,
            sleep=no_sleep,
        )

    return factory


def assert_safe_target(url: str, sessions: sessionmaker[Session]) -> None:
    name = make_url(url).database or ""
    if not any(marker in name for marker in SAFE_DB_MARKERS):
        raise SystemExit(
            f"Refusing to write synthetic data to database {name!r}: its name must contain "
            f"one of {', '.join(SAFE_DB_MARKERS)}."
        )
    with sessions() as s:
        if s.scalar(select(func.count()).select_from(Job)):
            raise SystemExit(f"Refusing: database {name!r} already holds jobs.")


def build(url: str, *, jobs: int, seed: int = 20261206, migrate: bool = True) -> Summary:
    started = time.monotonic()
    if migrate:
        cfg = Config("alembic.ini")
        cfg.attributes["database_url"] = url
        cfg.attributes["configure_logger"] = False
        command.upgrade(cfg, "head")
    sessions = session_factory(url)
    assert_safe_target(url, sessions)
    world = SyntheticWorld(jobs, seed)
    adapters = all_adapters()
    kinds = {k: a.kind.value for k, a in adapters.items()} | {"manual": "manual"}
    evaluation = EvaluationService(sessions, kinds)
    SourceService(sessions, adapters).sync_registry()
    runs = RunService(sessions, adapters, _fetcher(world), evaluation=evaluation)
    catalog = CatalogService(sessions)
    summary = Summary()

    for token in world.boards:
        catalog.add_company(
            ACTOR, _company(int(token.removeprefix("synthetic"))), ats="greenhouse",
            board_token=token,
        )  # fmt: skip
    with sessions.begin() as s:
        s.execute(update(CompanyBoard).values(verification_status="verified"))
    summary.companies = len(world.boards)

    # Three runs: initial load, then postings disappear (absent → closed after two runs).
    summary.runs.append(runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse", "remotive"])).status)  # fmt: skip
    world.drop(0.04)
    summary.runs.append(runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"])).status)  # fmt: skip
    # Simulated clock: pretend that first absent fetch happened 13 hours ago, so the next
    # complete fetch closes the posting by the real rule (two absences >= 12 h apart).
    with sessions.begin() as s:
        s.execute(text(
            "UPDATE job SET last_listed_at = last_listed_at - interval '14 hours' WHERE id IN "
            "(SELECT job_id FROM verification_check WHERE signal = 'absent')"))  # fmt: skip
        s.execute(text(
            "UPDATE verification_check SET at = at - interval '13 hours' WHERE signal = 'absent'"))  # fmt: skip
    summary.runs.append(runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"])).status)  # fmt: skip

    # Owner activity: preferences history, a schedule, manual intake, applications.
    prefs = PreferenceService(sessions, on_change=None)
    prefs.set_value(ACTOR, "experience.target_years", "8")
    prefs.set_value(ACTOR, "freshness.prefer_hours", "72")
    ScheduleService(sessions).create(ACTOR, "Every morning", "pipeline", "0 8 * * *")
    intake = IntakeService(sessions, _fetcher(world), evaluation)
    for i in range(5):
        intake.from_text(
            ACTOR,
            title=f"Senior Backend Engineer {i}",
            company=_company(9000 + i),
            text="Hybrid role. 7+ years with Java and Spring Boot. Synthetic posting.",
            location="Bengaluru, India",
        )
        summary.manual_jobs += 1
    tracker = TrackerService(sessions)
    rng = random.Random(seed + 1)  # noqa: S311
    with sessions() as s:
        open_ids = list(s.scalars(select(Job.id).where(Job.closed_at.is_(None)).order_by(Job.id)))
    for job_id in rng.sample(open_ids, k=min(len(open_ids), max(5, len(open_ids) // 100))):
        for step, status in enumerate(rng.choice(STATUS_PATHS)):
            tracker.set_status(
                ACTOR, str(job_id), status, note=f"Synthetic note {step}",
                idempotency_key=f"synthetic:{job_id}:{step}",
            )  # fmt: skip
        summary.applications += 1

    with sessions() as s:
        for table in ("company", "job", "source_job_identity", "source_observation", "job_score",
                      "verification_check", "application", "application_event", "run",
                      "raw_payload", "preference_revision", "audit_event", "dedupe_candidate"):  # fmt: skip
            summary.counts[table] = int(s.scalar(text(f'SELECT count(*) FROM "{table}"')) or 0)  # noqa: S608 (fixed names)
        summary.counts["closed_jobs"] = int(
            s.scalar(select(func.count()).select_from(Job).where(Job.closed_at.is_not(None))) or 0
        )
    summary.seconds = round(time.monotonic() - started, 1)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--jobs", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=20261206)
    args = parser.parse_args(argv)
    summary = build(args.database_url, jobs=args.jobs, seed=args.seed)
    print(json.dumps(summary.__dict__, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
