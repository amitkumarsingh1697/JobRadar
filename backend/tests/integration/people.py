"""A person whose choices the matching can score against, for list and score tests."""

from __future__ import annotations

from jobradar.application.actor import Actor
from jobradar.bootstrap import Services


def wants_jobs_in(svc: Services, *countries: str) -> None:
    """Office jobs anywhere in these countries are fine for the scope's user. Without any
    location of their own, every office is outside what they chose."""
    svc.search_prefs.put_locations(Actor.cli(), [{"country_code": c} for c in countries])
