"""Company catalog (spec §4A): curated companies and their ATS boards.

Boards are probed before use. A board becomes ``verified`` only after a live request
returned a valid response; ATS fetches use verified boards only.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.company_registry import find_company, now, record_status
from jobradar.application.dto import BoardView, CompanyView
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.domain.text import normalize_company_name
from jobradar.domain.urls import detect_ats
from jobradar.infrastructure.db.models import Company, CompanyBoard, CompanyDomain
from jobradar.infrastructure.db.session import transaction

COMPANY_STATUSES = ("approved", "watch", "blocked", "priority", "rejected")
FETCHABLE_ATS = ("greenhouse", "ashby", "lever", "workable")
_BOARD_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def validate_board(ats: str, board_token: str) -> tuple[str, str]:
    ats = ats.strip().lower()
    if ats not in FETCHABLE_ATS:
        raise ValidationFailedError(
            f"ATS {ats!r} is not supported for fetching. Supported: {', '.join(FETCHABLE_ATS)}"
        )
    token = board_token.strip()
    if not _BOARD_TOKEN.match(token):
        raise ValidationFailedError("board token may contain only letters, digits, '.', '_', '-'")
    return ats, token.lower()


def validate_company_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not 1 <= len(cleaned) <= 200:
        raise ValidationFailedError("company name must be 1-200 characters")
    if not normalize_company_name(cleaned):
        raise ValidationFailedError("company name must contain letters or digits")
    return cleaned


class CatalogService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def add_company(
        self,
        actor: Actor,
        name: str,
        *,
        ats: str | None = None,
        board_token: str | None = None,
        careers_url: str | None = None,
        domain: str | None = None,
        status: str = "approved",
    ) -> CompanyView:
        """Owner-initiated add. ``careers_url`` may replace ats+board when it is a known ATS URL."""
        name = validate_company_name(name)
        if status not in COMPANY_STATUSES:
            raise ValidationFailedError(f"status must be one of {', '.join(COMPANY_STATUSES)}")
        if domain is not None:
            domain = domain.strip().lower()
            if not _DOMAIN.match(domain):
                raise ValidationFailedError("domain is not a valid hostname")
        if careers_url and not (ats and board_token):
            detected = detect_ats(careers_url)
            if detected is None:
                raise ValidationFailedError(
                    "could not recognize a supported ATS in that URL; "
                    "inspection of arbitrary career portals arrives with company discovery"
                )
            if not detected.fetchable:
                raise ValidationFailedError(
                    f"{detected.ats} boards are recognized but not fetchable (SOURCE_FEASIBILITY)"
                )
            ats, board_token = detected.ats, detected.board_token
        board = validate_board(ats, board_token) if ats and board_token else None

        with transaction(self._sessions) as session:
            key = normalize_company_name(name)
            company = find_company(session, name)
            if company is None:
                company = Company(
                    name=name,
                    normalized_name=key,
                    domain=domain,
                    status=status,
                    first_discovered_at=now(),
                    discovered_via="owner",
                    decided_at=now(),
                )
                session.add(company)
                session.flush()
                audit.record(session, actor, "company.added", "company", str(company.id), name=name)
            elif company.status != status:
                record_status(
                    session,
                    actor,
                    company,
                    status,
                    idempotency_key=f"catalog:{uuid.uuid4()}",
                    reason="owner_added",
                )
            if domain and not company.domain:
                company.domain = domain
            if domain and session.get(CompanyDomain, domain) is None:
                session.add(
                    CompanyDomain(
                        domain=domain,
                        company_id=company.id,
                        role="primary",
                        source="owner",
                        confidence="medium",
                    )
                )
            if board:
                existing = session.scalar(
                    select(CompanyBoard).where(
                        CompanyBoard.ats == board[0], CompanyBoard.board_token == board[1]
                    )
                )
                if existing is None:
                    session.add(
                        CompanyBoard(company_id=company.id, ats=board[0], board_token=board[1])
                    )
                    audit.record(
                        session,
                        actor,
                        "company.board_added",
                        "company",
                        str(company.id),
                        ats=board[0],
                        board=board[1],
                    )
                elif existing.company_id != company.id:
                    raise ValidationFailedError(
                        f"board {board[0]}:{board[1]} already belongs to another company"
                    )
            session.flush()
            return _company_view(session, company)

    def set_status(self, actor: Actor, company_id: str, status: str) -> CompanyView:
        if status not in COMPANY_STATUSES:
            raise ValidationFailedError(f"status must be one of {', '.join(COMPANY_STATUSES)}")
        with transaction(self._sessions) as session:
            company = session.get(Company, _uuid(company_id))
            if company is None:
                raise NotFoundError("company not found")
            if company.status != status:
                record_status(
                    session, actor, company, status, idempotency_key=f"catalog:{uuid.uuid4()}"
                )
            return _company_view(session, company)

    def list_companies(self, status: str | None = None) -> list[CompanyView]:
        with self._sessions() as session:
            query = select(Company).order_by(Company.normalized_name)
            # Without a status: the owner's catalog only. Discovered companies are listed
            # with `jobradar discover list`.
            query = query.where(
                Company.status == status if status else Company.status.in_(COMPANY_STATUSES)
            )
            return [_company_view(session, c) for c in session.scalars(query)]


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationFailedError("invalid id") from exc


def _company_view(session: Session, company: Company) -> CompanyView:
    boards = session.scalars(
        select(CompanyBoard).where(CompanyBoard.company_id == company.id).order_by(CompanyBoard.ats)
    )
    return CompanyView(
        id=str(company.id),
        name=company.name,
        status=company.status,
        domain=company.domain,
        boards=[
            BoardView(
                b.ats,
                b.board_token,
                b.verification_status,
                b.verified_at,
                b.last_job_count,
                b.last_error,
            )
            for b in boards
        ],
    )
