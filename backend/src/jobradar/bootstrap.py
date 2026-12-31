"""Composition root: builds services with their concrete infrastructure.

Interfaces (CLI now; API, worker, scheduler and Telegram later) get services from here,
so every interface uses exactly the same business logic (ADR-031, one backend).
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.exc import SQLAlchemyError

from jobradar.application.account_data import AccountDataService
from jobradar.application.accounts import AccountService
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.admin_ops import AdminOpsService
from jobradar.application.ai_providers import AiProviderService
from jobradar.application.answers import AnswerService
from jobradar.application.apply_assist import ApplyAssistService
from jobradar.application.apply_prep import ApplyPrepService
from jobradar.application.auth import AuthService, DbFailureLimiter, ensure_owner
from jobradar.application.backups import BackupService
from jobradar.application.career import CareerService
from jobradar.application.catalog import CatalogService
from jobradar.application.company_directory import CompanyDirectoryService
from jobradar.application.compensation import CompensationService, FxService
from jobradar.application.contacts import ContactService
from jobradar.application.contributions import ContributionService
from jobradar.application.dedupe_review import DuplicateReviewService
from jobradar.application.digests import DigestService
from jobradar.application.discovery import DiscoveryService
from jobradar.application.doctor import DoctorService
from jobradar.application.eligibility_review import EligibilityReviewService
from jobradar.application.evaluation import EvaluationService
from jobradar.application.exports import ExportService
from jobradar.application.feed import FeedService
from jobradar.application.geo import GeoService
from jobradar.application.gmail import GmailService
from jobradar.application.identity import IdentityProvider, MultiUserIdentity, OwnerIdentity
from jobradar.application.ingestion import IngestionService
from jobradar.application.intake import IntakeService
from jobradar.application.mail import OutboxMailer
from jobradar.application.matching import MatchService
from jobradar.application.materials import MaterialsService
from jobradar.application.notifications import NotificationService
from jobradar.application.own_sources import FeedCatalog, OwnSourceService
from jobradar.application.plans import PlanService
from jobradar.application.preferences import PreferenceService
from jobradar.application.probe import ProbeService
from jobradar.application.profile_details import ProfileDetailsService
from jobradar.application.resumes import PERSONAL_LIMITS, SAAS_LIMITS, ResumeService
from jobradar.application.retention import RetentionService
from jobradar.application.review import ReviewService
from jobradar.application.roles import RoleService
from jobradar.application.round_up import RoundUpService
from jobradar.application.runs import RunService
from jobradar.application.schedules import ScheduleService
from jobradar.application.search import SearchService
from jobradar.application.search_prefs import SearchPreferenceService
from jobradar.application.shadow import ShadowService
from jobradar.application.source_admin import SourceAdminService
from jobradar.application.sources import SourceService
from jobradar.application.taxonomy import TaxonomyService
from jobradar.application.telegram import TelegramService
from jobradar.application.telegram_links import TelegramLinkService
from jobradar.application.tracker import TrackerService
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.application.worker import Worker
from jobradar.config.brand import brand_from
from jobradar.config.settings import Mode, Settings, get_settings
from jobradar.config.validation import check_settings
from jobradar.domain.fx import ECB_DAILY_URL
from jobradar.domain.intake import MANUAL_SOURCE
from jobradar.domain.plans import BETA, PERSONAL_SAVED_SEARCHES
from jobradar.domain.plans import PERSONAL as PERSONAL_PLAN
from jobradar.infrastructure.browser.apply_browser import PlaywrightApplyBrowser
from jobradar.infrastructure.crypto import DataKey, load_data_key
from jobradar.infrastructure.db import host_rate
from jobradar.infrastructure.db.scope import configure_scope
from jobradar.infrastructure.db.session import session_factory
from jobradar.infrastructure.gmail.client import GmailApi
from jobradar.infrastructure.gmail.oauth import TokenEndpoint
from jobradar.infrastructure.llm.client import OllamaClient
from jobradar.infrastructure.net.safe_fetch import HostRateLimiter, SafeFetcher
from jobradar.infrastructure.pgtools import PgTools
from jobradar.infrastructure.sources.own_feeds import OwnFeedsAdapter
from jobradar.infrastructure.sources.registry import all_adapters
from jobradar.infrastructure.telegram.client import BotApi


@dataclass(frozen=True, slots=True)
class Services:
    settings: Settings
    sources: SourceService
    catalog: CatalogService
    runs: RunService
    probe: ProbeService
    preferences: PreferenceService
    evaluation: EvaluationService
    tracker: TrackerService
    exports: ExportService
    intake: IntakeService
    discovery: DiscoveryService
    directory: CompanyDirectoryService  # JR-P1-03: open company registry
    materials: MaterialsService
    ai: AiProviderService
    own_sources: OwnSourceService
    auth: AuthService
    identity: IdentityProvider
    accounts: AccountService  # SaaS sign-up, verification, reset and sessions
    schedules: ScheduleService
    source_admin: SourceAdminService
    shadow: ShadowService
    worker: Worker  # started only by the server process (`jobradar api`)
    telegram: TelegramService
    round_up: RoundUpService
    telegram_links: TelegramLinkService  # SaaS: the official bot's account links
    official_bot: Callable[[], BotApi] | None  # SaaS: a client for the official bot, if set
    notifications: NotificationService
    gmail: GmailService
    backups: BackupService
    doctor: DoctorService
    upgrade_checks: UpgradeChecks
    compensation: CompensationService
    geo: GeoService
    taxonomy: TaxonomyService
    resumes: ResumeService
    career: CareerService
    profile_details: ProfileDetailsService
    eligibility_review: EligibilityReviewService
    roles: RoleService
    search_prefs: SearchPreferenceService
    matching: MatchService
    search: SearchService
    feed: FeedService
    review: ReviewService
    account_data: AccountDataService
    admin_ops: AdminOpsService
    contributions: ContributionService
    duplicates: DuplicateReviewService
    plans: PlanService
    fx: FxService
    contacts: ContactService
    retention: RetentionService
    apply_assist: ApplyAssistService
    answers: AnswerService
    apply_prep: ApplyPrepService


def build_services(settings: Settings | None = None) -> Services:
    settings = settings or get_settings()
    self_hosted = settings.mode is Mode.SELF_HOSTED
    # Unscoped work (CLI, scheduler, worker, bot) runs as the owner in the self-hosted
    # edition; in SaaS only while exactly one user exists (ADR-V2-008, M1.5 scopes all).
    configure_scope(fallback="owner" if self_hosted else "sole_user")
    sessions = session_factory(settings.database_url.get_secret_value())
    adapters = all_adapters()
    if self_hosted:  # feeds the owner adds (JR-P2-08); the shared edition reads only its own
        own = OwnFeedsAdapter(FeedCatalog(sessions), settings.user_agent)
        adapters[own.key] = own
    adapters_per_host = {
        host: a.rate_policy.min_interval_s for a in adapters.values() for host in a.hosts
    }

    def fetcher() -> SafeFetcher:
        return SafeFetcher(
            user_agent=settings.user_agent,
            timeout_s=settings.fetch_timeout_s,
            max_bytes=settings.fetch_max_bytes,
            rate_limiter=HostRateLimiter(
                min_interval_s=1.0,
                per_host=adapters_per_host,
                shared=lambda host, interval: host_rate.reserve(sessions, host, interval),
            ),
        )

    catalog = CatalogService(sessions)
    probe = ProbeService(sessions, adapters, fetcher)
    sources = SourceService(sessions, adapters)
    kinds = {key: a.kind.value for key, a in adapters.items()} | {MANUAL_SOURCE: "manual"}
    evaluation = EvaluationService(sessions, kinds, mirror_match=settings.match_source == "v1")
    exports = ExportService(
        sessions, settings.data_dir, brand_from(settings).name, settings.match_source
    )
    system = Actor(ActorKind.SYSTEM, "pipeline")
    preferences = PreferenceService(sessions, on_change=evaluation.reevaluate_open)

    model_hosts = frozenset(
        h.strip().lower() for h in settings.llm_allowed_hosts.split(",") if h.strip()
    )

    def llm() -> OllamaClient:
        return OllamaClient(
            settings.llm_base_url,
            settings.llm_model,
            timeout_s=settings.llm_timeout_s,
            allowed_hosts=model_hosts,
        )

    def data_key() -> DataKey:
        raw = settings.data_key.get_secret_value() if settings.data_key else ""
        return load_data_key(settings.data_dir, raw or None)

    ai = AiProviderService(
        sessions,
        data_key,
        llm if settings.llm_enabled else None,
        local_model=settings.llm_model,
        local_hosts=model_hosts,
        timeout_s=settings.llm_timeout_s,
    )

    runs = RunService(
        sessions,
        adapters,
        fetcher,
        concurrency=settings.source_concurrency,
        raw_ttl_days=settings.raw_payload_ttl_days,
        evaluation=evaluation,
        export_hook=(lambda rid: exports.export_run(system, rid)) if settings.auto_export else None,
        saas=not self_hosted,
        match_source=settings.match_source,
    )
    directory = CompanyDirectoryService(
        sessions, fetcher, preferences=preferences, saas=not self_hosted
    )
    discovery = DiscoveryService(
        sessions,
        adapters,
        fetcher,
        user_agent=settings.user_agent,
        preferences=preferences,
        recognize=directory.recognize,
    )
    materials = MaterialsService(
        sessions,
        settings.data_dir,
        ai.current,
        tailor_cover_letters=settings.llm_cover_letters,
        match_source=settings.match_source,
    )
    schedules = ScheduleService(sessions)
    plan = PERSONAL_PLAN if self_hosted else BETA
    notifications = NotificationService(
        sessions, runs, exports, preferences,
        caps={} if self_hosted else {"instant_alert": BETA.limit("instant_alerts") or 0},
    )  # fmt: skip

    tracker = TrackerService(sessions)
    # Self-hosted: one process, in-memory limiter. SaaS: shared, per account and IP prefix.
    auth = AuthService(
        sessions,
        limiter=None if self_hosted else DbFailureLimiter(sessions),
        saas=not self_hosted,
    )
    # No email provider is approved yet (cost, DEC-06): messages go to a private local
    # outbox, and SaaS staging/production refuse to start (config/validation.py).
    accounts = AccountService(
        sessions,
        OutboxMailer(settings.data_dir / "mail_outbox"),
        auth.limiter,
        public_origin=settings.api_public_origin or f"http://127.0.0.1:{settings.api_port}",
    )
    identity: IdentityProvider = (
        OwnerIdentity(auth) if self_hosted else MultiUserIdentity(auth, accounts)
    )

    def mail(access_token: Callable[[], str]) -> GmailApi:
        return GmailApi(access_token, base_url=settings.gmail_api_base)

    gmail = GmailService(sessions, data_key, TokenEndpoint, mail, tracker)
    backups = BackupService(
        sessions,
        settings.database_url.get_secret_value(),
        settings.data_dir,
        data_key,
        PgTools(container=settings.db_container),
    )

    def bot(token: str) -> BotApi:
        return BotApi(token, base_url=settings.telegram_api_base)

    telegram = TelegramService(sessions, data_key, bot)
    official_token = ""
    if settings.official_bot_token is not None and not self_hosted:
        official_token = settings.official_bot_token.get_secret_value()
    official_bot = (lambda: bot(official_token)) if official_token else None
    telegram_links = TelegramLinkService(
        sessions,
        bot_username=settings.brand_bot_username,
        available=official_bot is not None and settings.telegram_webhook_path is not None,
        notifications=notifications,
    )
    retention = RetentionService(sessions)

    def apply_browser() -> PlaywrightApplyBrowser:
        return PlaywrightApplyBrowser(
            settings.data_dir / "apply-assist" / "browser-profile",
            channel=settings.apply_browser_channel or None,
        )

    apply_assist = ApplyAssistService(
        sessions,
        settings.data_dir,
        preferences,
        apply_browser,
        notify=notifications.text,
        notify_file=notifications.document,
    )

    def server_up() -> bool:
        host = settings.api_host if settings.api_host not in ("0.0.0.0", "::") else "127.0.0.1"  # noqa: S104
        try:
            response = httpx.get(f"http://{host}:{settings.api_port}/healthz", timeout=3)
        except httpx.HTTPError:
            return False
        return response.status_code == 200

    doctor = DoctorService(
        sessions,
        settings.data_dir,
        expected_head=_expected_head,
        data_key=data_key,
        server_up=server_up,
        schedules=schedules,
        telegram=telegram,
        gmail=gmail,
        backups=backups,
        llm=llm if settings.llm_enabled else None,
        ai=ai,
        config_issues=lambda: check_settings(settings),
        isolation_required=not self_hosted,
    )

    if self_hosted:
        with suppress(SQLAlchemyError):  # database down or mid-upgrade: doctor reports it
            ensure_owner(sessions)

    compensation = CompensationService(sessions)
    shadow = ShadowService(sessions, settings.data_dir)
    matching = MatchService(
        sessions,
        settings.data_dir,
        publish=settings.match_source == "new",
        priority_step=settings.role_priority_step,
        require_family=settings.require_role_family,
        family_gate=settings.role_family_gate,
        max_required_years=settings.experience_max_years,
    )
    if settings.match_source == "new":  # new jobs get their match score with the evaluation
        evaluation.use_matching(matching.run_unscored)
    if self_hosted and settings.role_family_gate:
        runs.use_title_gate(matching.title_gate)  # shared SaaS ingestion is never gated
    search = SearchService(
        sessions,
        max_saved=PERSONAL_SAVED_SEARCHES if self_hosted else BETA.limit("saved_searches"),
        match_source=settings.match_source,
    )
    resumes = ResumeService(
        sessions,
        settings.data_dir,
        data_key,
        limits=PERSONAL_LIMITS if self_hosted else SAAS_LIMITS,  # SAAS_LIMITS.stored = beta plan
    )
    account_data = AccountDataService(sessions, settings.data_dir, resumes)
    digests = DigestService(sessions, search, notifications)
    answers = AnswerService(sessions)
    apply_prep = ApplyPrepService(
        sessions, answers, data_dir=settings.data_dir, gmail=gmail if self_hosted else None,
        fetcher=fetcher, explain=matching.explain,
    )  # fmt: skip
    apply_assist.require_approval(apply_prep.approved)
    apply_assist.ask_when_closed(notifications.ask_submitted)
    round_up = RoundUpService(
        sessions,
        search,
        notifications,
        explain=matching.explain,
        allowed=lambda: preferences.current().prefs.alerts.enabled,
    )
    notifications.use_round_up(lambda: round_up.settings().enabled)

    def job_messages() -> dict[str, Any]:  # hourly; saved searches first, so theirs win
        return {
            **dataclasses.asdict(digests.run()),
            "round_up": dataclasses.asdict(round_up.run()),
        }

    def account_upkeep() -> dict[str, Any]:
        erased = [] if self_hosted else accounts.purge_due(account_data.purge_user)
        return {"exports_expired": account_data.expire(), "accounts_erased": len(erased)}

    rescore = matching.request_rescore_in
    fx_daily = settings.fx_daily if settings.fx_daily is not None else not self_hosted
    fx = FxService(sessions, fetch_ecb=lambda: _fetch_text(fetcher, ECB_DAILY_URL))
    ingestion = IngestionService(
        sessions, runs, adapters, fetcher, evaluation=evaluation,
        saas=not self_hosted, raw_ttl_days=settings.raw_payload_ttl_days, matching=matching,
    )  # fmt: skip

    return Services(
        settings=settings,
        sources=sources,
        source_admin=SourceAdminService(sessions),
        shadow=shadow,
        catalog=catalog,
        runs=runs,
        probe=probe,
        preferences=preferences,
        evaluation=evaluation,
        tracker=tracker,
        exports=exports,
        intake=IntakeService(sessions, fetcher, evaluation),
        discovery=discovery,
        directory=directory,
        materials=materials,
        ai=ai,
        own_sources=OwnSourceService(
            sessions, adapters, fetcher, catalog, probe, sources, settings.user_agent
        ),
        auth=auth,
        identity=identity,
        accounts=accounts,
        schedules=schedules,
        worker=Worker(
            sessions,
            runs,
            discovery,
            materials,
            schedules,
            on_run_finished=notifications.run_finished,
            gmail=gmail,
            on_mail_synced=notifications.mail_synced,
            backups=backups,
            alert=notifications.text,
            retention=retention,
            ingestion=ingestion,
            collect_due=not self_hosted,
            fx=fx if fx_daily else None,
            compensation=compensation,
            shadow=shadow,
            matching=matching,
            account_upkeep=account_upkeep,
            digests=job_messages,
        ),
        telegram=telegram,
        round_up=round_up,
        telegram_links=telegram_links,
        official_bot=official_bot,
        notifications=notifications,
        gmail=gmail,
        backups=backups,
        doctor=doctor,
        upgrade_checks=UpgradeChecks(
            sessions,
            expected_head=_expected_head,
            baseline=lambda: backups.counts_before(_expected_head()),
        ),
        retention=retention,
        apply_assist=apply_assist,
        answers=answers,
        apply_prep=apply_prep,
        compensation=compensation,
        geo=GeoService(sessions),
        taxonomy=TaxonomyService(sessions),
        resumes=resumes,
        career=CareerService(sessions, on_change=rescore),
        profile_details=ProfileDetailsService(sessions),
        eligibility_review=EligibilityReviewService(sessions, runs, matching),
        roles=RoleService(sessions, on_change=rescore),
        search_prefs=SearchPreferenceService(
            sessions, personal=self_hosted, on_change=rescore, mirror_floor=preferences.set_value
        ),
        matching=matching,
        search=search,
        feed=FeedService(sessions, search),
        account_data=account_data,
        admin_ops=AdminOpsService(sessions),
        contributions=ContributionService(sessions, discovery, notifications),
        duplicates=DuplicateReviewService(sessions),
        plans=PlanService(sessions, plan),
        review=ReviewService(
            sessions, personal=self_hosted, unclear_jobs=lambda: runs.job_counts().review
        ),
        fx=fx,
        contacts=ContactService(sessions),
    )


def _fetch_text(factory: Callable[[], SafeFetcher], url: str) -> str:
    async def go() -> str:
        async with factory() as fetcher:
            response = await fetcher.get(url, allowed_content_types=["text/xml", "application/xml"])
            return response.text()

    return asyncio.run(go())


@lru_cache(maxsize=1)
def _expected_head() -> str | None:
    """The newest migration in the source tree (None when run outside a checkout)."""
    from alembic.config import Config  # noqa: PLC0415
    from alembic.script import ScriptDirectory  # noqa: PLC0415

    ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    if not ini.is_file():
        return None
    return ScriptDirectory.from_config(Config(str(ini))).get_current_head()


@lru_cache(maxsize=1)
def services() -> Services:
    return build_services()
