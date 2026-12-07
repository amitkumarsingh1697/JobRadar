"""SourcePolicy (SOURCE_GOVERNANCE §3, CANONICAL §4): who may collect what, per edition."""

from __future__ import annotations

import pytest

from jobradar.domain.source_policy import PERMITTED, provider_verdict, source_verdict
from jobradar.infrastructure.db.models import PERMISSIONS, SOURCE_STATUSES

OPERATIONAL = {"approved", "active", "degraded"}


@pytest.mark.parametrize("permission", PERMISSIONS)
def test_personal_edition_keeps_collecting_unless_forbidden(permission: str) -> None:
    allowed = provider_verdict(permission, saas=False).allowed
    assert allowed == (permission not in {"prohibited", "manual_only"})


@pytest.mark.parametrize("permission", PERMISSIONS)
def test_saas_needs_a_positive_provider_permission(permission: str) -> None:
    assert provider_verdict(permission, saas=True).allowed == (permission in PERMITTED)


@pytest.mark.parametrize("status", SOURCE_STATUSES)
@pytest.mark.parametrize("saas", [False, True])
def test_only_operational_sources_are_collected(status: str, saas: bool) -> None:
    verdict = source_verdict("documented_public_api", status, "documented_public_api", saas=saas)
    assert verdict.allowed == (status in OPERATIONAL)
    if not verdict.allowed:
        assert status in verdict.reason


def test_needs_legal_review_blocks_saas_but_not_the_personal_edition() -> None:
    assert source_verdict("needs_legal_review", "active", "unknown", saas=False).allowed
    blocked = source_verdict("needs_legal_review", "active", "unknown", saas=True)
    assert not blocked.allowed and "needs_legal_review" in blocked.reason


def test_saas_needs_both_levels() -> None:
    assert not source_verdict("documented_public_api", "active", "unknown", saas=True).allowed
    assert not source_verdict("unknown", "active", "permitted_by_employer", saas=True).allowed
    assert source_verdict("documented_public_api", "active", "official_feed", saas=True).allowed


@pytest.mark.parametrize("saas", [False, True])
def test_a_prohibited_source_is_never_collected(saas: bool) -> None:
    assert not source_verdict("documented_public_api", "active", "prohibited", saas=saas).allowed
    assert not source_verdict("prohibited", "active", "documented_public_api", saas=saas).allowed
