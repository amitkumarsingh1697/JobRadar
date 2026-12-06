"""Identity port (ADR-V2-009, DEC-02.4, EB-011).

Interfaces authenticate requests through ``IdentityProvider`` only, so the way accounts
are created and signed in to can change (multi-user accounts in SaaS, an external
identity provider later) without touching the API, the bot or the services.

Today there is one implementation, ``OwnerIdentity``: the self-hosted single owner with
the existing password sign-in (``AuthService``). SaaS registration and sign-in arrive
with the multi-user identity in V2-1; until then ``JR_MODE=saas`` is refused at start-up.
"""

from __future__ import annotations

from typing import Protocol

from jobradar.application.actor import Actor
from jobradar.application.auth import AuthService, SessionView
from jobradar.application.capabilities import NotAvailableInModeError


class IdentityProvider(Protocol):
    def authenticate(self, token: str | None) -> SessionView:
        """The live session for a session token, or ``NotAuthenticatedError``."""
        ...

    def create_identity(self, actor: Actor, *, email: str, password: str) -> str:
        """Register a new account; returns its id."""
        ...

    def link_identity(self, actor: Actor, *, provider: str, subject: str) -> None:
        """Attach an external sign-in (for example Google) to the signed-in account."""
        ...


class OwnerIdentity:
    """The personal edition's single owner. Accounts are never created over the network."""

    def __init__(self, auth: AuthService) -> None:
        self._auth = auth

    def authenticate(self, token: str | None) -> SessionView:
        return self._auth.authenticate(token)

    def create_identity(self, actor: Actor, *, email: str, password: str) -> str:
        raise NotAvailableInModeError(
            "This installation has one owner; set the password with `jobradar auth set-password`."
        )

    def link_identity(self, actor: Actor, *, provider: str, subject: str) -> None:
        raise NotAvailableInModeError("External sign-in is not available in this installation.")
