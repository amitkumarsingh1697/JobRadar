"""A visible browser window that opens an application form and fills it (Phase 8).

This module never presses a submit control, never answers a CAPTCHA and never signs in.
It fills the fields in a :class:`FillPlan`, takes a screenshot, and then leaves the
window open for the owner, who checks the form and submits it themselves (or closes
the window). Navigation away from the allowed application hosts is blocked, so the
window can't be steered to another site by the page.

Playwright drives the owner's installed Google Chrome when there is one (no download),
otherwise Playwright's own Chromium (`uv run playwright install chromium`). The window
uses its own profile folder under the data directory, never the owner's Chrome profile.
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jobradar.domain.answers import normalize, reply_to
from jobradar.domain.apply_assist import (
    ALLOWED_HOSTS,
    FieldFill,
    FieldKind,
    FillPlan,
    blocker_in,
    looks_like_submit,
)

PAGE_TIMEOUT_MS = 45_000
FIELD_TIMEOUT_MS = 2_000
MAX_CONTROLS = 80
IDENTITY_KEYS = frozenset({"email", "first_name", "name"})


class BrowserUnavailableError(RuntimeError):
    """No browser could be started (Playwright or Chromium missing, or no screen)."""


@dataclass(slots=True)
class FillOutcome:
    status: str  # ready | needs_you | closed | failed
    filled: list[str] = field(default_factory=list)
    left_for_you: list[str] = field(default_factory=list)
    note: str | None = None
    final_url: str | None = None
    screenshot: Path | None = None


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme in ("about", "data", "blob"):
        return True
    return parts.scheme == "https" and host in ALLOWED_HOSTS


def _allowed_resource(url: str) -> bool:
    # Pages load scripts, styles and fonts from CDNs; only top-level navigations are
    # restricted to the application hosts.
    return urlsplit(url).scheme in ("https", "data", "blob", "about")


class PlaywrightApplyBrowser:
    def __init__(
        self,
        profile_dir: Path,
        *,
        headless: bool = False,
        channel: str | None = "chrome",
        executable_path: str | None = None,
        route_hook: Callable[[Any], None] | None = None,
    ) -> None:
        self._profile_dir = profile_dir
        self._headless = headless
        self._channel = channel
        self._executable = executable_path
        self._route_hook = route_hook  # tests serve fixture pages through this

    def run(
        self,
        plan: FillPlan,
        screenshot: Path,
        *,
        on_ready: Callable[[FillOutcome], None],
        stop: threading.Event,
        hold_s: float,
    ) -> FillOutcome:
        try:
            from playwright.sync_api import Error as PwError  # noqa: PLC0415
            from playwright.sync_api import sync_playwright  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover - dependency is pinned
            raise BrowserUnavailableError("Playwright is not installed (run `uv sync`)") from exc

        self._profile_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            context = self._launch(pw, PwError)
            try:
                return self._drive(context, plan, screenshot, on_ready, stop, hold_s, PwError)
            finally:
                with contextlib.suppress(PwError):
                    context.close()

    # ------------------------------------------------------------ internals

    def _launch(self, pw: Any, pw_error: type[Exception]) -> Any:
        options: dict[str, Any] = {
            "headless": self._headless,
            "viewport": None if not self._headless else {"width": 1280, "height": 900},
            "accept_downloads": False,
            "args": ["--no-first-run", "--no-default-browser-check"],
        }
        attempts: list[dict[str, Any]] = []
        if self._executable:
            attempts.append({"executable_path": self._executable})
        else:
            if self._channel:
                attempts.append({"channel": self._channel})
            attempts.append({})
        last: Exception | None = None
        for extra in attempts:
            try:
                return pw.chromium.launch_persistent_context(
                    str(self._profile_dir), **options, **extra
                )
            except pw_error as exc:
                last = exc
        raise BrowserUnavailableError(
            "Could not open a browser window. Install Google Chrome, or run "
            "`uv run playwright install chromium` in the backend folder"
            + (f" ({str(last).splitlines()[0][:200]})" if last else "")
        )

    def _drive(
        self,
        context: Any,
        plan: FillPlan,
        screenshot: Path,
        on_ready: Callable[[FillOutcome], None],
        stop: threading.Event,
        hold_s: float,
        pw_error: type[Exception],
    ) -> FillOutcome:
        page = context.pages[0] if context.pages else context.new_page()

        def guard(route: Any) -> None:
            request = route.request
            if request.is_navigation_request() and request.frame == page.main_frame:
                if not _allowed(request.url):
                    route.abort("blockedbyclient")
                    return
            elif not _allowed_resource(request.url):
                route.abort("blockedbyclient")
                return
            if self._route_hook is not None:
                self._route_hook(route)
                return
            route.continue_()

        context.route("**/*", guard)
        outcome = FillOutcome(status="ready")
        try:
            page.goto(plan.target.form_url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
            # Busy pages never go idle; the form is usually there already.
            with contextlib.suppress(pw_error):
                page.wait_for_load_state("networkidle", timeout=10_000)
        except pw_error as exc:
            outcome.status = "failed"
            outcome.note = f"the application page did not load ({str(exc).splitlines()[0][:200]})"
            return outcome

        if not _allowed(page.url):
            outcome.status = "needs_you"
            outcome.note = "the page moved to a site apply assist does not fill"
        else:
            reason = blocker_in(_visible_text(page, pw_error))
            if reason:
                outcome.status = "needs_you"
                outcome.note = f"Stopped: {reason}. Apply assist never gets past these."
            else:
                for item in plan.fields:
                    if _fill(page, item, pw_error):
                        outcome.filled.append(item.label)
                    else:
                        outcome.left_for_you.append(item.label)
                _answer_rest(page, plan, outcome, pw_error)
                filled_keys = {f.key for f in plan.fields if f.label in outcome.filled}
                if not filled_keys & IDENTITY_KEYS:
                    outcome.status = "needs_you"
                    outcome.note = (
                        "the form's name and email fields weren't found, so nothing was "
                        "filled for certain. Please fill the form yourself."
                    )
                else:
                    submit = _submit_label(page, pw_error)
                    outcome.note = (
                        f"Check every field, answer the remaining questions, then press "
                        f"“{submit}” yourself."
                        if submit
                        else "Check every field and answer the remaining questions, then "
                        "submit it yourself."
                    )
        outcome.left_for_you.extend(plan.skipped)
        outcome.final_url = page.url
        try:
            screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshot), full_page=True, timeout=15_000)
            outcome.screenshot = screenshot
        except pw_error:
            outcome.screenshot = None
        on_ready(outcome)

        # Leave the window for the owner. It closes when they close it, when they stop
        # the assist, or when the hold time runs out.
        deadline = time.monotonic() + hold_s
        while not stop.is_set() and time.monotonic() < deadline:
            if page.is_closed():
                break
            try:
                outcome.final_url = page.url
                page.wait_for_timeout(1000)
            except pw_error:
                break
        closed = FillOutcome(
            status="closed",
            filled=outcome.filled,
            left_for_you=outcome.left_for_you,
            final_url=outcome.final_url,
            screenshot=outcome.screenshot,
            note=(
                "You stopped the assist."
                if stop.is_set()
                else "The window was closed."
                if page.is_closed()
                else "The window was closed after the hold time ran out."
            ),
        )
        return closed


def _visible_text(page: Any, pw_error: type[Exception]) -> str:
    try:
        return str(page.inner_text("body", timeout=5_000))[:200_000]
    except pw_error:
        return ""


def _fill(page: Any, item: FieldFill, pw_error: type[Exception]) -> bool:
    for selector in item.selectors:
        locator = page.locator(selector).first
        try:
            if locator.count() == 0:
                continue
            return _put(locator, item, pw_error)
        except pw_error:
            continue
    for label in item.labels:
        locator = page.get_by_label(re.compile(rf"^\s*{re.escape(label)}\s*\*?\s*$", re.I)).first
        try:
            if locator.count() == 0:
                continue
            return _put(locator, item, pw_error)
        except pw_error:
            continue
    return False


def _put(locator: Any, item: FieldFill, pw_error: type[Exception]) -> bool:
    try:
        if item.kind is FieldKind.FILE:
            if locator.get_attribute("type", timeout=FIELD_TIMEOUT_MS) != "file":
                return False
            locator.set_input_files(item.value, timeout=FIELD_TIMEOUT_MS)
            return True
        if item.kind is FieldKind.CHOICE:
            return _choose(locator, item.value, pw_error)
        kind = (locator.get_attribute("type", timeout=FIELD_TIMEOUT_MS) or "text").lower()
        if (locator.get_attribute("role", timeout=FIELD_TIMEOUT_MS) or "") == "combobox":
            return False  # typing into a list picks nothing
        if kind not in ("text", "email", "tel", "url", "search"):
            return False
        if not locator.is_editable(timeout=FIELD_TIMEOUT_MS):
            return False
        if locator.input_value(timeout=FIELD_TIMEOUT_MS).strip():
            return True  # already filled (by the owner or the browser): keep it
        locator.fill(item.value, timeout=FIELD_TIMEOUT_MS)
        return True
    except pw_error:
        return False


def _choose(locator: Any, value: str, pw_error: type[Exception]) -> bool:
    """Pick the option that says exactly ``value`` in a select or a searchable list."""
    page = locator.page
    exact = re.compile(rf"^\s*{re.escape(value)}\s*$", re.I)
    if locator.evaluate("el => el.tagName", timeout=FIELD_TIMEOUT_MS) == "SELECT":
        options = locator.locator("option").all_inner_texts()
        hits = [o for o in options if exact.match(o)]
        if len(hits) != 1:
            return False
        locator.select_option(label=hits[0].strip(), timeout=FIELD_TIMEOUT_MS)
        return True
    if (locator.get_attribute("role", timeout=FIELD_TIMEOUT_MS) or "") != "combobox":
        return False
    try:
        locator.click(timeout=FIELD_TIMEOUT_MS)
        # Only the open list: closed selects on the page have options with the same words.
        option = page.locator("[role=option]:visible").filter(has_text=exact)
        option.first.wait_for(state="visible", timeout=FIELD_TIMEOUT_MS)
        if option.count() != 1:
            raise ValueError
        option.first.click(timeout=FIELD_TIMEOUT_MS)
        return True
    except (pw_error, ValueError):
        with contextlib.suppress(pw_error):
            locator.press("Escape", timeout=FIELD_TIMEOUT_MS)
        return False


# The question a control answers, whether it must be answered, and whether it still is empty.
_QUESTION_JS = """el => {
  const type = (el.getAttribute('type') || '').toLowerCase();
  if (['hidden','file','submit','button','password','radio','checkbox'].includes(type)) return null;
  if (!el.offsetParent) return null;
  const by = (el.getAttribute('aria-labelledby') || '').split(/\\s+/)
    .map(id => id && document.getElementById(id)).filter(Boolean);
  const from = by.length ? by : Array.from(el.labels || []);
  let text = from.map(n => { const c = n.cloneNode(true);
    c.querySelectorAll('select,textarea,input,option').forEach(x => x.remove());
    return c.textContent; }).join(' ') || el.getAttribute('aria-label') || '';
  text = text.replace(/\\s+/g, ' ').trim();
  const required = el.required || el.getAttribute('aria-required') === 'true'
    || /[*\u2731]\\s*$/.test(text);
  return {text: text.replace(/[*\u2731]\\s*$/, '').trim().slice(0, 500), required,
          empty: !(el.value || '').trim(),
          choice: el.tagName === 'SELECT' || el.getAttribute('role') === 'combobox'};
}"""


def _answer_rest(
    page: Any, plan: FillPlan, outcome: FillOutcome, pw_error: type[Exception]
) -> None:
    """Fill questions the form shows with approved answers, and list the ones still empty."""
    known = {normalize(x) for x in (*outcome.filled, *outcome.left_for_you, *plan.skipped)}
    try:
        controls = page.locator("input, textarea, select").all()[:MAX_CONTROLS]
    except pw_error:
        return
    for control in controls:
        try:
            q = control.evaluate(_QUESTION_JS, timeout=FIELD_TIMEOUT_MS)
        except pw_error:
            continue
        if not q or not q["text"] or normalize(q["text"]) in known:
            continue
        # A select shows its first option from the start, so "not empty" says nothing.
        if not q["empty"] and not q["choice"]:
            continue
        answer = reply_to(q["text"], plan.if_asked, plan.job_countries).answer
        if answer is not None:
            kind = FieldKind.CHOICE if q["choice"] else FieldKind.TEXT
            if _put(control, FieldFill(q["text"], q["text"], answer.text, kind), pw_error):
                outcome.filled.append(q["text"])
                known.add(normalize(q["text"]))
                continue
        if q["required"] or answer is not None:
            outcome.left_for_you.append(q["text"])
            known.add(normalize(q["text"]))


def _submit_label(page: Any, pw_error: type[Exception]) -> str | None:
    try:
        candidates = page.locator("button, input[type=submit]").all()
    except pw_error:
        return None
    for node in candidates[:60]:
        try:
            text = (node.inner_text(timeout=500) or node.get_attribute("value") or "").strip()
        except pw_error:
            continue
        if text and looks_like_submit(text):
            return text[:60]
    return None
