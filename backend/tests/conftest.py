from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "sources"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture(autouse=True)
def _edition_for_personal_tests(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Personal-edition features exist only in self-hosted mode (EDITIONS.md, TC-MODE-04).

    Their tests pin that mode, so the suite's SaaS leg (JR_MODE=saas) runs everything
    else in SaaS mode and these unchanged in self-hosted mode.
    """
    if request.node.get_closest_marker("personal"):
        monkeypatch.setenv("JR_MODE", "self_hosted")
