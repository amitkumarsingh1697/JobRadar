"""May a source be collected automatically? (SOURCE_GOVERNANCE §3, CANONICAL §4).

The rule lives in code, not data, so no permission is ever invented in the database:

* An employer source is collected only in an operational status
  (approved, active, degraded).
* ``prohibited`` at either level, or ``manual_only``, is never collected.
* Personal edition (self-hosted): personal use, as v1 always did. A source whose
  permission is ``unknown`` or ``needs_legal_review`` is still collected, so the owner's
  instance keeps collecting exactly what it collected before (DEC-11.3: "keep
  self-hosted use unchanged").
* SaaS: both the provider and, for employer boards, the employer source need a positive
  permission (documented public API, official feed, licence or the employer's written
  permission). ``needs_legal_review`` blocks until counsel resolves it.
"""

from __future__ import annotations

from dataclasses import dataclass

COLLECTABLE_STATUSES = frozenset({"approved", "active", "degraded"})
PERMITTED = frozenset(
    {"documented_public_api", "official_feed", "licensed", "permitted_by_employer"}
)
NEVER = frozenset({"prohibited", "manual_only"})


@dataclass(frozen=True, slots=True)
class Verdict:
    allowed: bool
    reason: str = ""


ALLOWED = Verdict(True)


def provider_verdict(permission: str, *, saas: bool) -> Verdict:
    """The provider as a whole (feeds and boards alike)."""
    if permission in NEVER:
        return Verdict(False, f"provider permission is {permission}")
    if saas and permission not in PERMITTED:
        return Verdict(False, f"provider permission is {permission} (SaaS needs a review)")
    return ALLOWED


def source_verdict(
    provider_permission: str, status: str, permission: str, *, saas: bool
) -> Verdict:
    """One employer source (an employer's board on a provider)."""
    provider = provider_verdict(provider_permission, saas=saas)
    if not provider.allowed:
        return provider
    if status not in COLLECTABLE_STATUSES:
        return Verdict(False, f"source status is {status}")
    if permission in NEVER:
        return Verdict(False, f"source permission is {permission}")
    if saas and permission not in PERMITTED:
        return Verdict(False, f"source permission is {permission} (SaaS needs a review)")
    return ALLOWED
