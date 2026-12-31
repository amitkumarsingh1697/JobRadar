"""Capability registry: every user-facing feature, its edition, layer and interfaces.

One list answers three questions for every interface (EDITIONS.md §2, ADR-V2-020,
ADR-V2-023):

* **Edition** — is the feature offered in this ``JR_MODE``? A request for a feature the
  edition does not offer gets ``404 not_available_in_mode`` from the API, and the bot
  neither lists nor runs its commands (PRD-MODE-002, PRD-MODE-005).
* **Layer** — Everyday, Operations or Advanced, so navigation and permissions can be
  derived instead of hand-maintained.
* **Parity** — which API routes and Telegram commands belong to it. Tests check that
  every API route and every bot command belongs to exactly one capability, so a new
  feature cannot skip the registry.

API routes are written as the FastAPI path templates under ``/api/v1``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

from jobradar.application.errors import AppError
from jobradar.config.settings import Mode

API_PREFIX = "/api/v1"
API_V2_PREFIX = "/api/v2"
BOTH = frozenset({Mode.SELF_HOSTED, Mode.SAAS})
PERSONAL = frozenset({Mode.SELF_HOSTED})
SAAS_ONLY = frozenset({Mode.SAAS})


class Layer(StrEnum):
    EVERYDAY = "everyday"
    OPERATIONS = "operations"
    ADVANCED = "advanced"


class NotAvailableInModeError(AppError):
    code = "not_available_in_mode"


@dataclass(frozen=True, slots=True)
class Capability:
    key: str
    title: str
    layer: Layer
    editions: frozenset[Mode]
    api: tuple[str, ...] = ()
    telegram: tuple[str, ...] = ()
    telegram_buttons: tuple[str, ...] = ()  # callback-data prefixes (the part before ':')

    def offered_in(self, mode: Mode) -> bool:
        return mode in self.editions


CAPABILITIES: tuple[Capability, ...] = (
    # ------------------------------------------------------------------ everyday
    Capability(
        "jobs", "Browse jobs and see why they match", Layer.EVERYDAY, BOTH,
        api=("/dashboard/summary", "/jobs", "/jobs/counts", "/jobs/{job_id}"),
        telegram=("status", "dashboard", "top", "jobs", "job", "others", "listings", "why",
                  "sheet", "review", "canapply", "notforme", "undecide"),
        telegram_buttons=("why", "in"),
    ),
    Capability(
        "applications", "Track applications", Layer.EVERYDAY, BOTH,
        api=("/applications", "/jobs/{job_id}/status", "/v2/jobs/{job_id}/submission"),
        telegram=("applications", "submitted"),  # and one per status (/applied, /interview …)
        telegram_buttons=("st",),
    ),
    Capability(
        "companies", "Follow, review and add companies", Layer.EVERYDAY, BOTH,
        api=("/companies", "/companies/{company_id}", "/companies/{company_id}/decision",
             "/companies/decisions", "/companies/directory", "/companies/directory/{qid}/track"),
        telegram=("companies", "company", "addcompany", "approve", "priority", "watch",
                  "block", "reject"),
        telegram_buttons=("co", "ic"),
    ),
    Capability(
        "plan", "Your plan and usage", Layer.EVERYDAY, BOTH,
        api=("/me/usage", "/plans"),
    ),
    Capability(
        "contributions", "Suggest employers and report wrong job details",
        Layer.EVERYDAY, SAAS_ONLY,
        api=("/v2/employer-suggestions", "/v2/jobs/{job_id}/reports", "/v2/job-reports"),
    ),
    Capability(
        "find_companies", "Find new companies", Layer.EVERYDAY, BOTH,
        api=("/discovery/runs",),
        telegram=("discover",),
    ),
    Capability(
        "preferences", "Job preferences", Layer.EVERYDAY, BOTH,
        api=("/preferences", "/preferences/locations", "/preferences/search",
             "/preferences/employers", "/preferences/employers/{employer_id}", "/countries"),
        telegram=("prefs",),
    ),
    Capability(
        "materials", "Claim-cited tailored resumes and cover letters", Layer.EVERYDAY, PERSONAL,
        api=("/profile", "/materials", "/materials/{material_id}/download",
             "/materials/{material_id}/review", "/jobs/{job_id}/materials"),
        telegram=("materials", "docs", "reviewed"),
        telegram_buttons=("mat",),
    ),
    Capability(
        "apply_assist", "Fill application forms on this computer", Layer.EVERYDAY, PERSONAL,
        api=("/apply-assist", "/apply-assist/{assist_id}", "/apply-assist/{assist_id}/stop",
             "/apply-assist/{assist_id}/screenshot", "/jobs/{job_id}/apply-assist",
             "/v2/answers", "/v2/answers/{answer_id}", "/v2/jobs/{job_id}/application",
             "/v2/jobs/{job_id}/application/approve", "/v2/jobs/{job_id}/application/draft"),
        telegram=("assist", "answers"),
        telegram_buttons=("ap", "sb"),
    ),
    Capability(
        "resumes", "Upload resumes and see what was read from them", Layer.EVERYDAY, BOTH,
        api=("/resumes", "/resumes/{resume_id}", "/resumes/{resume_id}/primary",
             "/resumes/{resume_id}/extract", "/resumes/{resume_id}/extraction",
             "/resumes/{resume_id}/file"),
    ),
    Capability(
        "career_profile", "Your career profile: skills, jobs, education", Layer.EVERYDAY, BOTH,
        api=("/career/profile", "/career/profile/links", "/career/profile/confirm",
             "/career/profile/from-resume", "/career/details", "/career/details/cover-letter",
             "/career/profile/history", "/career/profile/history/{version}", "/career/skills",
             "/career/skills/review", "/career/skills/{skill_row_id}", "/career/{section}",
             "/career/{section}/{entry_id}", "/career/roles", "/career/roles/suggest",
             "/career/roles/{candidate_role_id}", "/career/search-strategy", "/role-families"),
    ),
    Capability(
        "job_search", "Search jobs, save or hide them, and keep saved searches",
        Layer.EVERYDAY, BOTH,
        api=("/v2/jobs/search", "/v2/jobs/list", "/v2/jobs/options",
             "/v2/jobs/{job_id}", "/v2/jobs/{job_id}/save",
             "/v2/jobs/{job_id}/dismiss", "/v2/jobs/{job_id}/postings",
             "/v2/jobs/{job_id}/eligibility",
             "/v2/feed", "/v2/feed/sections", "/v2/feed/facets", "/v2/feed/seen",
             "/v2/saved-jobs", "/v2/saved-searches", "/v2/review",
             "/v2/saved-searches/{search_id}", "/v2/saved-searches/{search_id}/duplicate",
             "/v2/saved-searches/{search_id}/run"),
    ),
    Capability(
        "notifications", "Notification inbox and delivery settings", Layer.EVERYDAY, BOTH,
        api=("/notifications", "/notifications/{notification_id}/read",
             "/notifications/read-all", "/preferences/notifications",
             "/v2/round-up", "/v2/round-up/preview"),
        telegram=("roundup",),
    ),
    Capability(
        "account", "Your account, profile and signed-in devices", Layer.EVERYDAY, BOTH,
        api=("/me", "/me/sessions", "/me/sessions/{session_id}", "/me/consents", "/me/exports",
             "/me/export", "/me/export/{export_id}/download", "/me/deletion/cancel"),
    ),
    Capability(
        "accounts", "Sign up, verify email and reset password", Layer.EVERYDAY, SAAS_ONLY,
        api=("/auth/register", "/auth/verify-email", "/auth/verify-email/resend",
             "/auth/password/forgot", "/auth/password/reset", "/auth/password/change"),
    ),
    # ---------------------------------------------------------------- operations
    Capability(
        "discovery_runs", "Run discovery and see run history", Layer.OPERATIONS, BOTH,
        api=("/runs", "/runs/{run_id}", "/runs/{run_id}/cancel", "/tasks/{task_id}"),
        telegram=("run", "runs", "cancel"),
    ),
    Capability(
        "schedules", "System schedules", Layer.OPERATIONS, BOTH,
        api=("/schedules", "/schedules/preview", "/schedules/{schedule_id}",
             "/schedules/{schedule_id}/pause", "/schedules/{schedule_id}/resume"),
        telegram=("schedules", "schedule"),
        telegram_buttons=("sc",),
    ),
    Capability(
        "sources", "Job sources and their health", Layer.OPERATIONS, BOTH,
        api=("/sources",),
    ),
    Capability(
        "source_admin", "Employer sources, source runs and source health", Layer.OPERATIONS,
        BOTH,
        api=("/admin/employer-sources", "/admin/employer-sources/{source_id}",
             "/admin/employer-sources/{source_id}/refresh", "/admin/source-runs",
             "/admin/source-runs/{run_id}", "/admin/source-health"),
    ),
    Capability(
        "admin_ops", "Platform health, failed background tasks and the audit log",
        Layer.OPERATIONS, BOTH,
        api=("/admin/overview", "/admin/tasks", "/admin/tasks/{task_id}/retry",
             "/admin/tasks/{task_id}/cancel", "/admin/audit-events"),
    ),
    Capability(
        "admin_users", "Accounts: suspend or reinstate", Layer.OPERATIONS, SAAS_ONLY,
        api=("/admin/users", "/admin/users/{user_id}/suspend",
             "/admin/users/{user_id}/reinstate", "/admin/users/{user_id}/usage"),
    ),
    Capability(
        "admin_dedupe", "Review possible duplicate jobs and employers",
        Layer.OPERATIONS, BOTH,
        api=("/admin/dedupe-candidates", "/admin/dedupe-candidates/{candidate_id}/decision",
             "/admin/dedupe-candidates/{candidate_id}/split", "/admin/employer-merge-candidates",
             "/admin/employer-merge-candidates/{candidate_id}/decision"),
    ),
    Capability(
        "admin_review", "Review employer suggestions and job reports",
        Layer.OPERATIONS, SAAS_ONLY,
        api=("/admin/employer-suggestions", "/admin/employer-suggestions/{suggestion_id}/decision",
             "/admin/job-reports", "/admin/job-reports/{report_id}/resolve"),
    ),
    Capability(
        "official_bot", "Telegram through the official bot", Layer.EVERYDAY, SAAS_ONLY,
        api=("/v2/me/telegram", "/v2/me/telegram/link-token",
             "/v2/telegram/webhook/{path_secret}"),
        telegram=("disconnect",),
        telegram_buttons=("lk",),
    ),
    Capability(
        "own_telegram_bot", "Your own Telegram bot", Layer.OPERATIONS, PERSONAL,
        api=("/integrations/telegram", "/integrations/telegram/token",
             "/integrations/telegram/test", "/integrations/telegram/unlink",
             "/integrations/telegram/pairing",
             "/integrations/telegram/pairing/{pairing_id}/confirm",
             "/integrations/telegram/pairing/{pairing_id}/reject"),
        telegram=("unlink",),
    ),
    Capability(
        "ai_provider", "Choose which AI writes with you", Layer.OPERATIONS, PERSONAL,
        api=("/v2/ai", "/v2/ai/active", "/v2/ai/providers/{provider}",
             "/v2/ai/providers/{provider}/models", "/v2/ai/providers/{provider}/test"),
        telegram=("ai",),
    ),
    Capability(
        "own_sources", "Add your own job sources and single jobs", Layer.OPERATIONS, PERSONAL,
        api=("/v2/sources/check", "/v2/sources", "/v2/sources/feeds",
             "/v2/sources/feeds/{feed_id}", "/v2/sources/jobs"),
        telegram=("addsource", "feeds"),
    ),
    Capability(
        "gmail_sync", "Gmail sync of job emails", Layer.OPERATIONS, PERSONAL,
        api=("/integrations/gmail", "/integrations/gmail/sync", "/integrations/gmail/filters",
             "/emails", "/emails/{email_id}", "/emails/{email_id}/accept",
             "/emails/{email_id}/dismiss", "/emails/{email_id}/undo",
             "/emails/{email_id}/kind", "/emails/{email_id}/done"),
        telegram=("gmail", "emails", "email"),
        telegram_buttons=("em",),
    ),
)  # fmt: skip

# Routes that belong to no feature: sign-in, session handling and the public brand.
CORE_API = frozenset({"/auth/csrf", "/auth/session", "/auth/me", "/brand", "/brand/logo"})
CORE_TELEGRAM = frozenset({"start", "help"})


def by_key(key: str) -> Capability:
    for cap in CAPABILITIES:
        if cap.key == key:
            return cap
    raise KeyError(key)


def offered(mode: Mode, *, admin: bool = True) -> list[Capability]:
    """Capabilities of the edition; in SaaS only admins get Operations and Advanced."""
    return [c for c in CAPABILITIES if c.offered_in(mode) and (admin or not needs_admin(c, mode))]


def needs_admin(cap: Capability, mode: Mode) -> bool:
    """SaaS operations are the operator's (DEC-10.5); the personal edition has one owner."""
    return mode is Mode.SAAS and cap.layer is not Layer.EVERYDAY


def for_api_path(path: str) -> Capability | None:
    """The capability that owns a request path (``/api/v1/...``), if any. Version 2
    routes are declared with a ``/v2`` prefix (``/api/v2/feed`` is ``/v2/feed``)."""
    if path.startswith(API_V2_PREFIX + "/"):
        rest = "/v2" + (path[len(API_V2_PREFIX) :].rstrip("/") or "")
    elif path.startswith(API_PREFIX + "/"):
        rest = path[len(API_PREFIX) :].rstrip("/") or "/"
    else:
        return None
    for pattern, cap in _api_patterns():
        if pattern.fullmatch(rest):
            return cap
    return None


def for_telegram_command(command: str) -> Capability | None:
    for cap in CAPABILITIES:
        if command in cap.telegram:
            return cap
    return None


def for_telegram_button(prefix: str) -> Capability | None:
    for cap in CAPABILITIES:
        if prefix in cap.telegram_buttons:
            return cap
    return None


def ensure_offered(cap: Capability | None, mode: Mode) -> None:
    if cap is not None and not cap.offered_in(mode):
        raise NotAvailableInModeError(f"{cap.title} is not available in this edition.")


@lru_cache(maxsize=1)
def _api_patterns() -> tuple[tuple[re.Pattern[str], Capability], ...]:
    out = []
    for cap in CAPABILITIES:
        for template in cap.api:
            parts = re.split(r"\{[a-z_]+\}", template)
            out.append((re.compile("[^/]+".join(re.escape(p) for p in parts)), cap))
    return tuple(out)
