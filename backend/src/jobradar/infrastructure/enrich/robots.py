"""robots.txt checks for company websites (RFC 9309), always through SafeFetcher.

- 2xx: obey the rules for our user agent.
- 4xx (except 429): no usable robots.txt, so access is allowed (RFC 9309 §2.3.1.3).
- 429, 5xx, timeouts and network errors: treated as "disallow everything" for this run.
"""

from __future__ import annotations

from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from jobradar.infrastructure.net.safe_fetch import FetchError, HTTPStatusError, SafeFetcher


class RobotsCache:
    def __init__(self, fetcher: SafeFetcher, user_agent: str) -> None:
        self._fetcher = fetcher
        self._agent = user_agent
        self._rules: dict[str, RobotFileParser | bool] = {}
        self.requests = 0

    async def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        rules = self._rules.get(origin)
        if rules is None:
            rules = await self._load(origin)
            self._rules[origin] = rules
        if isinstance(rules, bool):
            return rules
        return rules.can_fetch(self._agent, url)

    async def _load(self, origin: str) -> RobotFileParser | bool:
        self.requests += 1
        try:
            response = await self._fetcher.get(
                f"{origin}/robots.txt", allowed_content_types=["text/plain"]
            )
        except HTTPStatusError as exc:
            return exc.status != 429 and 400 <= exc.status < 500
        except FetchError:
            return False
        parser = RobotFileParser()
        parser.parse(response.text().splitlines())
        return parser
