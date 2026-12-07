"""Identity port (ADR-V2-009, DEC-02.4, EB-011).

Interfaces authenticate requests through ``IdentityProvider`` only, so the way accounts
are created and signed in to can change (multi-user accounts in SaaS, an external
identity provider later) without touching the API, the bot or the services.

Two implementations:

* ``OwnerIdentity``: the self-hosted single owner with the existing password sign-in
  (``AuthService``). Accounts are never created over the network.
* ``MultiUserIdentity``: SaaS accounts (``AccountService``). A session only counts while
  its user is active or waiting for email verification, so suspending or deleting an
  account ends its sessions at once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from jobradar.application.actor import Actor
from jobradar.application.auth import AuthService, NotAuthenticatedError, SessionView
from jobradar.application.capabilities import NotAvailableInModeError

if TYPE_CHECKING:
    from jobradar.application.accounts import AccountService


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


class MultiUserIdentity:
    """SaaS accounts: sign-up happens through ``AccountService.register`` (the API)."""

    def __init__(self, auth: AuthService, accounts: AccountService) -> None:
        self._auth = auth
        self._accounts = accounts

    def authenticate(self, token: str | None) -> SessionView:
        view = self._auth.authenticate(token)
        if view.user_id is None or not self._accounts.can_sign_in(view.user_id):
            raise NotAuthenticatedError("Your session has ended. Sign in again.")
        return view

    def create_identity(self, actor: Actor, *, email: str, password: str) -> str:
        raise NotAvailableInModeError("Accounts are created through the sign-up page.")

    def link_identity(self, actor: Actor, *, provider: str, subject: str) -> None:
        raise NotAvailableInModeError("External sign-in arrives before public beta (V2-6).")
