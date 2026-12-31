"""Telegram commands and buttons (TELEGRAM_INTERFACE.md §2).

Handlers only parse input, call one application service and format the answer, so the
bot does exactly what the web API does. ``Dispatcher.handle`` takes one Bot API update
and returns the actions to perform; it never talks to Telegram itself, which keeps every
rule (who may do what) testable without a network.

Security rules enforced here:
* private chats only; the bot leaves any group or channel it is added to;
* every command and every button checks the sender's numeric user id against the one
  linked account; strangers get one short refusal (at most every 10 minutes) and no data;
* the only thing a stranger can do is present a pairing code, which authorizes nothing
  until the owner confirms it in the CLI or web page;
* button presses use the callback id as the idempotency key, so a double tap changes a
  status once.
"""

from __future__ import annotations

import re
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

from jobradar.application import capabilities
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import RateLimitedError
from jobradar.application.errors import AppError, NotFoundError, ValidationFailedError
from jobradar.application.exports import ExportFilters
from jobradar.application.refs import short
from jobradar.application.runs import JobFilters
from jobradar.application.schedules import PRESETS
from jobradar.application.worker import TaskView
from jobradar.bootstrap import Services
from jobradar.config.brand import DEFAULT_NAME as DEFAULT_BRAND
from jobradar.config.brand import brand_from
from jobradar.config.settings import Mode
from jobradar.domain.postings import posting_place
from jobradar.domain.tracker import AppStatus
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
Buttons = list[list[dict[str, str]]]
STRANGER_REPLY = "This is a private bot."
SOURCE_LEVEL = {
    "fully": "Works fully",
    "partly": "Works partly",
    "already": "Already covered",
    "manual": "By hand only",
    "unsupported": "Can't be read",
}
STRANGER_EVERY_S = 600
JOB_STATUSES = [s.value for s in AppStatus]
COMPANY_DECISIONS = ("approved", "priority", "watch", "rejected", "blocked")
MATERIAL_KINDS = ("resume_in", "resume_us", "cover_letter")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
URL_RE = re.compile(r"^https?://\S{4,2000}$")
_ID_TOKEN = re.compile(r"^#?[0-9a-fA-F-]{6,36}$")
PAGE = 5
OTHERS_PAGE = 6

COMMANDS: list[tuple[str, str]] = [
    ("status", "Dashboard: best matches, tracker, last run"),
    ("run", "Run the job search now"),
    ("runs", "Recent runs"),
    ("top", "Top matches: /top 10"),
    ("jobs", "Search jobs: /jobs java lead"),
    ("job", "One job: /job <id>"),
    ("listings", "Where this job is posted, and possible duplicates: /listings <id>"),
    ("why", "Why a job scored as it did: /why <id>"),
    ("review", "Jobs that need your review, with what is missing"),
    ("canapply", "You can apply to this job: /canapply <id> [note]"),
    ("notforme", "This job is not for you: /notforme <id> [note]"),
    ("undecide", "Let matching decide again: /undecide <id>"),
    ("materials", "Tailored resumes and cover letter: /materials <id>"),
    ("docs", "Send the documents already made: /docs <id>"),
    ("reviewed", "Mark a job's latest documents as reviewed: /reviewed <id>"),
    ("assist", "Review, then open and fill the form on your Mac: /assist <id> [stop]"),
    ("submitted", "Record that you applied: /submitted <id> [confirmation number]"),
    ("answers", "Your saved answers for application forms"),
    ("applications", "Your tracker: /applications [status]"),
    ("schedules", "Recurring runs; /schedule add|pause|resume|delete"),
    ("companies", "Companies: /companies [suggested|approved|...]"),
    ("company", "One company: /company <id>"),
    ("addcompany", "Watch a careers page: /addcompany <url>"),
    ("discover", "Find new companies now"),
    ("prefs", "Preferences; /prefs set <path> <value>"),
    ("sheet", "Ranked jobs as an Excel file"),
    ("emails", "Job emails: /emails [action|review|processed|interview|rejection|alert]"),
    ("email", "One email: /email <id> [yes|no|undo|done|kind <kind>|<status> <job id>]"),
    ("gmail", "Gmail status; /gmail sync to check now"),
    ("roundup", "Job round-up; /roundup now, on, off, every 6, min 70"),
    ("ai", "Which AI writes with you; /ai use local"),
    ("addsource", "Check a careers page or job feed link, then add it"),
    ("feeds", "Job feeds you added"),
    ("unlink", "Unlink this Telegram account"),
    ("help", "All commands"),
]


def commands_for(mode: Mode) -> list[tuple[str, str]]:
    """The bot's command menu for an edition (EDITIONS.md: personal-only commands vanish)."""
    return [
        (c, d)
        for c, d in COMMANDS
        if (cap := capabilities.for_telegram_command(c)) is None or cap.offered_in(mode)
    ]


def help_text(mode: Mode, brand: str = DEFAULT_BRAND) -> str:
    return "\n".join(
        [
            f"{brand} commands:",
            *[f"/{c} - {d}" for c, d in commands_for(mode)],
            "",
            "Status: /shortlisted, /applied, /interview, /offer, /rejected, /skipped, /withdrawn"
            " <job id> [note]",
            "Companies: /approve, /priority, /watch, /block <id> [more ids]; "
            "/reject <id> [more ids] <reason>",
            "You can also paste a job link to add it, or write 'run my search now'.",
        ]
    )


HELP = help_text(Mode.SELF_HOSTED)


@dataclass(slots=True)
class Action:
    kind: str  # send | edit | answer | document | leave
    chat_id: int = 0
    text: str = ""
    buttons: Buttons | None = None
    message_id: int | None = None
    callback_id: str | None = None
    data: bytes | None = None
    filename: str | None = None
    mime: str | None = None


@dataclass(slots=True)
class _Ctx:
    chat_id: int
    user_id: int
    actor: Actor
    out: list[Action] = field(default_factory=list)

    def say(self, text: str, buttons: Buttons | None = None) -> None:
        self.out.append(Action("send", self.chat_id, text, buttons))


class Dispatcher:
    def __init__(self, services: Services, clock: Callable[[], float] = time.monotonic) -> None:
        self.s = services
        self.mode = services.settings.mode
        self.brand = brand_from(services.settings).name
        self._clock = clock
        self._stranger_seen: dict[int, float] = {}
        self._pending_urls: dict[str, str] = {}

    # ------------------------------------------------------------------ entry

    def handle(self, update: dict[str, Any]) -> list[Action]:
        try:
            if "message" in update:
                return self._message(update["message"])
            if "callback_query" in update:
                return self._callback(update["callback_query"])
            if "my_chat_member" in update:
                chat = update["my_chat_member"].get("chat") or {}
                if chat.get("type") != "private" and isinstance(chat.get("id"), int):
                    return [Action("leave", chat["id"])]
        except Exception as exc:  # one bad update never stops the bot
            log.error("telegram.update_failed", error=redact(f"{type(exc).__name__}: {exc}"))
        return []

    # --------------------------------------------------------------- messages

    def _message(self, msg: dict[str, Any]) -> list[Action]:
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        chat_id, user_id = chat.get("id"), sender.get("id")
        if not isinstance(chat_id, int) or not isinstance(user_id, int):
            return []
        if chat.get("type") != "private":
            return [Action("leave", chat_id)]
        if sender.get("is_bot"):
            return []
        text = str(msg.get("text") or "").strip()[:4000]
        linked = self.s.telegram.linked()
        if text.startswith("/start ") and (linked is None or linked.user_id != user_id):
            return self._pair(chat_id, user_id, sender, text.split(maxsplit=1)[1])
        if linked is None or linked.user_id != user_id:
            return self._stranger(chat_id, user_id)
        self.s.telegram.touch(user_id, delivery="ok")
        ctx = _Ctx(chat_id, user_id, Actor(ActorKind.TELEGRAM, str(user_id)))
        try:
            self._command(ctx, text)
        except RateLimitedError as exc:
            ctx.say(str(exc))
        except AppError as exc:
            ctx.say(_friendly(exc))
        return ctx.out

    def _pair(self, chat_id: int, user_id: int, sender: dict[str, Any], code: str) -> list[Action]:
        name = " ".join(
            str(sender.get(k) or "") for k in ("first_name", "last_name") if sender.get(k)
        )
        try:
            phrase = self.s.telegram.claim(code.strip()[:64], user_id, chat_id, name or "?")
        except RateLimitedError:
            return []
        if phrase is None:
            return [
                Action(
                    "send", chat_id, f"This code is not valid. Create a new one in {self.brand}."
                )
            ]
        return [
            Action(
                "send",
                chat_id,
                f"Pairing request received. Confirm it in {self.brand} (web page or "
                f"`jobradar telegram pair`).\nCheck phrase: {phrase}",
            )
        ]

    def _stranger(self, chat_id: int, user_id: int) -> list[Action]:
        now = self._clock()
        last = self._stranger_seen.get(user_id)
        if last is not None and now - last < STRANGER_EVERY_S:
            return []
        if len(self._stranger_seen) > 1000:
            self._stranger_seen.clear()
        self._stranger_seen[user_id] = now
        return [Action("send", chat_id, STRANGER_REPLY)]

    def _command(self, ctx: _Ctx, text: str) -> None:
        if not text:
            return
        if not text.startswith("/"):
            self._free_text(ctx, text)
            return
        head, _, rest = text.partition(" ")
        cmd = head[1:].split("@", 1)[0].lower()
        args = rest.strip()
        cap = capabilities.for_telegram_command(cmd)
        if cap is not None and not cap.offered_in(self.mode):
            ctx.say("I don't know that command. Send /help for the list.")
            return
        handler = self._handlers().get(cmd)
        if handler is not None:
            handler(ctx, args)
        elif cmd in JOB_STATUSES:
            self._set_status(ctx, cmd, args)
        elif cmd in ("approve", "priority", "watch", "block", "reject"):
            self._decide(ctx, cmd, args)
        else:
            ctx.say("I don't know that command. Send /help for the list.")

    def _handlers(self) -> dict[str, Callable[[_Ctx, str], None]]:
        return {
            "start": lambda c, a: c.say(
                f"Linked to {self.brand}. " + help_text(self.mode, self.brand)
            ),
            "help": lambda c, a: c.say(help_text(self.mode, self.brand)),
            "status": self._status,
            "dashboard": self._status,
            "run": self._run,
            "runs": self._runs,
            "cancel": self._cancel,
            "top": self._top,
            "jobs": self._jobs,
            "job": self._job,
            "others": self._listings,  # v1 name, kept as an alias (M4.5)
            "listings": self._listings,
            "why": self._why,
            "review": self._review,
            "canapply": lambda ctx, args: self._verdict(ctx, args, "eligible"),
            "notforme": lambda ctx, args: self._verdict(ctx, args, "ineligible"),
            "undecide": self._undecide,
            "materials": self._materials,
            "docs": self._docs,
            "reviewed": self._reviewed,
            "assist": self._assist,
            "answers": self._answers,
            "submitted": self._submitted,
            "applications": self._applications,
            "schedules": self._schedules,
            "schedule": self._schedule,
            "companies": self._companies,
            "company": self._company,
            "addcompany": self._add_company,
            "addsource": self._add_source,
            "feeds": self._feeds,
            "discover": self._discover,
            "prefs": self._prefs,
            "sheet": self._sheet,
            "emails": self._emails,
            "email": self._email,
            "gmail": self._gmail,
            "roundup": self._roundup,
            "ai": self._ai,
            "unlink": self._unlink,
        }

    def _free_text(self, ctx: _Ctx, text: str) -> None:
        lower = text.lower()
        if URL_RE.match(text):
            key = secrets.token_hex(4)
            if len(self._pending_urls) > 50:
                self._pending_urls.clear()
            self._pending_urls[key] = text
            ctx.say(
                f"Add this job to {self.brand}?",
                [[{"text": "Add job", "callback_data": f"in:{key}"},
                  {"text": "Watch as company", "callback_data": f"ic:{key}"}]],
            )  # fmt: skip
        elif re.search(r"\b(run|start)\b.*\b(search|scan|now)\b", lower):
            self._run(ctx, "")
        elif re.search(r"\b(top|best)\b", lower):
            self._top(ctx, "")
        elif re.search(r"\bstatus|dashboard\b", lower):
            self._status(ctx, "")
        else:
            ctx.say("Send /help to see what I can do, or paste a job link.")

    # ------------------------------------------------------------- dashboard

    def _status(self, ctx: _Ctx, args: str) -> None:
        runs = self.s.runs.list_runs(1)
        top = self.s.runs.list_jobs(3, eligibility=["eligible"], sort="priority")
        apps = self.s.tracker.list(None, limit=500)
        counts: dict[str, int] = {}
        for a in apps:
            counts[a.status] = counts.get(a.status, 0) + 1
        companies = self.s.discovery.counts_by_status()
        lines = [self.brand]
        if runs:
            r = runs[0]
            lines.append(f"Last run: {r.status}, {_when(r.finished_at or r.created_at)}")
        else:
            lines.append("No runs yet. Send /run.")
        lines.append(
            "Tracker: "
            + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "nothing tracked yet")
        )
        lines.append(
            f"Companies: {companies.get('approved', 0)} approved, "
            f"{companies.get('suggested', 0)} waiting for review"
        )
        nxt = [s for s in self.s.schedules.all() if s.enabled and s.next_run_at]
        if nxt:
            first = min(nxt, key=lambda s: s.next_run_at or datetime.max.replace(tzinfo=UTC))
            lines.append(f"Next scheduled: {first.name}, {_when(first.next_run_at)}")
        if top:
            lines.append("Best matches:")
            lines += [f"  {_score(j.priority)} {j.title} · {j.company} #{short(j.id)}" for j in top]
        ctx.say("\n".join(lines))

    # ------------------------------------------------------------------- runs

    def _run(self, ctx: _Ctx, args: str) -> None:
        run_id = self.s.worker.run_now(ctx.actor, "manual_telegram")
        ctx.say(f"Job search started (#{short(run_id)}). I'll send a summary when it finishes.")

    def _runs(self, ctx: _Ctx, args: str) -> None:
        runs = self.s.runs.list_runs(8)
        if not runs:
            ctx.say("No runs yet. Send /run.")
            return
        lines = [
            f"#{short(r.id)} {r.kind.replace('_', ' ')} · {r.status} · {r.trigger}"
            f"{' (fixture)' if r.is_fixture else ''} · {_when(r.started_at or r.created_at)}"
            for r in runs
        ]
        ctx.say("Recent runs:\n" + "\n".join(lines))

    def _cancel(self, ctx: _Ctx, args: str) -> None:
        run_id = self.s.runs.resolve_run(_need(args, "/cancel <run id>"))
        self.s.runs.request_cancel(ctx.actor, run_id)
        ctx.say(f"Cancel requested for run #{short(run_id)}.")

    # ------------------------------------------------------------------- jobs

    def _top(self, ctx: _Ctx, args: str) -> None:
        n = _int(args, default=5, low=1, high=20)
        jobs = self.s.runs.list_jobs(n, eligibility=["eligible"], sort="priority")
        if not jobs:
            ctx.say("No eligible jobs yet.")
            return
        ctx.say(f"Top {len(jobs)} matches:")
        for j in jobs:
            ctx.say(*self.job_card(j.id))

    def _jobs(self, ctx: _Ctx, args: str) -> None:
        needle = args.casefold()[:100]
        rows = self.s.runs.list_jobs(200, eligibility=["eligible", "uncertain"], sort="priority")
        if needle:
            rows = [j for j in rows if needle in f"{j.title} {j.company}".casefold()]
        if not rows:
            ctx.say("No matching jobs.")
            return
        lines = [
            f"{_score(j.priority)} {j.title} · {j.company} · {j.eligibility} #{short(j.id)}"
            + (f" · also posted {j.also_posted}×" if j.also_posted else "")
            for j in rows[:15]
        ]
        more = f"\n…and {len(rows) - 15} more. Narrow it: /jobs <words>" if len(rows) > 15 else ""
        ctx.say("\n".join(lines) + more + "\nOpen one: /job <id>")

    def _job(self, ctx: _Ctx, args: str) -> None:
        job_id = self.s.runs.resolve_job(_need(args, "/job <job id>"))
        ctx.say(*self.job_card(job_id))

    def job_card(self, job_id: str) -> tuple[str, Buttons]:
        j = self.s.runs.get_job(job_id)
        try:
            status = self.s.tracker.get(job_id).status
        except NotFoundError:
            status = "new"
        place = posting_place(j.locations, j.remote_type)
        lines = [
            f"{j.title}",
            f"{j.company} · {place}",
            f"Match {_score(j.priority)} · {j.eligibility} · India: {j.india_eligibility}",
            f"Your status: {status} · #{short(j.id)}" + (" · FIXTURE" if j.is_fixture else ""),
        ]
        if j.also_posted:
            times = "time" if j.also_posted == 1 else "times"
            lines.append(f"Also posted {j.also_posted} more {times}: /listings {short(j.id)}")
        hexid = j.id.replace("-", "")
        rows: Buttons = [
            [
                {"text": "Shortlist", "callback_data": f"st:{hexid}:shortlisted"},
                {"text": "Applied", "callback_data": f"st:{hexid}:applied"},
                {"text": "Skip", "callback_data": f"st:{hexid}:skipped"},
            ],
            [
                {"text": "Why?", "callback_data": f"why:{hexid}"},
                {"text": "Resume + letter", "callback_data": f"mat:{hexid}"},
            ],
        ]
        posting, apply = _safe_url(j.url), _safe_url(j.apply_url)
        links = [{"text": "Open posting", "url": posting}] if posting else []
        if apply and apply != posting:
            links.append({"text": "Apply", "url": apply})
        if links:
            rows.append(links)
        return "\n".join(lines), rows

    def _listings(self, ctx: _Ctx, args: str) -> None:
        """EB-074: every posting merged into this job, and possible duplicates."""
        ref = _need(args, "/listings <job id>").split(" ")[0]
        jid = self.s.runs.resolve_job(ref)
        info = self.s.search.postings(jid)
        posts = info["postings"]
        lines = [f"Posted {len(posts)} time{'s' if len(posts) != 1 else ''} · #{short(jid)}"]
        for p in posts[:OTHERS_PAGE]:
            where = f" · {p['location_as_posted']}" if p["location_as_posted"] else ""
            link = _safe_url(p["url"])
            lines.append(f"• {p['source_name']}{where}" + (f"\n  {link}" if link else ""))
        if len(posts) > OTHERS_PAGE:
            lines.append(f"…and {len(posts) - OTHERS_PAGE} more.")
        dupes = info["possible_duplicates"]
        if dupes:
            lines.append("Possible duplicates (not merged; each keeps its own card):")
            for d in dupes[:OTHERS_PAGE]:
                lines.append(f"• {d['title']} · {d['reason']} · /job {short(d['job_id'])}")
        ctx.say("\n".join(lines))

    def _why(self, ctx: _Ctx, args: str) -> None:
        job_id = self.s.runs.resolve_job(_need(args, "/why <job id>"))
        ctx.say(self.explain(job_id))

    def explain(self, job_id: str) -> str:
        match = self.s.matching.explain(uuid.UUID(job_id))
        if match is not None:
            return self._explain_match(job_id, match)
        x = self.s.evaluation.explain(job_id)
        fit = "unknown" if x.fitness is None else f"{x.fitness:.0f}"
        lines = [
            f"{x.title} · {x.company}",
            f"Eligibility: {x.eligibility} · India: {x.india_eligibility}",
            f"Priority {x.priority:.0f} · Fitness {fit} · Confidence {x.confidence}",
        ]
        if x.reasons:
            lines += ["Rejected because:", *[f"  - {r}" for r in x.reasons[:6]]]
        if x.uncertainties:
            lines += ["Uncertain:", *[f"  - {u}" for u in x.uncertainties[:6]]]
        if x.india_evidence:
            lines += ["India evidence:"]
            lines += [
                f'  - {e.get("source", "")}: "{e.get("quote", "")[:200]}"'
                for e in x.india_evidence[:3]
            ]
        if x.gaps:
            lines += ["Gaps:", *[f"  - {g}" for g in x.gaps[:6]]]
        return "\n".join(lines)

    def _explain_match(self, job_id: str, match: dict[str, Any]) -> str:
        j = self.s.runs.get_job(job_id)
        by_you = " (your decision)" if j.eligibility_source == "you" else ""
        fit = "unknown" if match["relevance"] is None else f"{match['relevance']:.0f}"
        lines = [
            f"{j.title} · {j.company}",
            f"Match {_score(j.priority)} of 100 · {j.eligibility}{by_you}",
            f"Profile fit {fit}, judged on {match['coverage']:.0%} of the usual evidence · "
            f"Preferences {match['preference_fit']:.0f}",
        ]
        for heading, tones in (("Why it matches:", ("good",)),
                               ("Watch out:", ("blocker", "concern")),
                               ("Also:", ("info",))):  # fmt: skip
            texts = [r["text"] for r in match["reasons"] if r["tone"] in tones]
            if texts:
                lines += [heading, *[f"  - {t[:250]}" for t in texts[:6]]]
        return "\n".join(lines)

    def _set_status(
        self, ctx: _Ctx, status: str, args: str, idempotency_key: str | None = None
    ) -> None:
        ref, _, note = _need(args, f"/{status} <job id> [note]").partition(" ")
        job_id = self.s.runs.resolve_job(ref)
        change = self.s.tracker.set_status(
            ctx.actor, job_id, status, note=note.strip()[:2000] or None,
            idempotency_key=idempotency_key,
        )  # fmt: skip
        app = change.application
        verb = "Saved" if change.changed else "Already"
        ctx.say(f"{verb}: {app.title} · {app.company} is {app.status}.")

    # -------------------------------------------------------------- materials

    def _materials(self, ctx: _Ctx, args: str) -> None:
        job_id = self.s.runs.resolve_job(_need(args, "/materials <job id>"))
        self.generate(ctx, job_id)

    def generate(self, ctx: _Ctx, job_id: str) -> None:
        for kind in MATERIAL_KINDS:
            self.s.worker.generate(ctx.actor, job_id, kind, on_done=self._deliver)
        ctx.say(
            "Making an India resume, a US resume and a cover letter. I'll send each file here "
            "when it's ready (the local model can take a few minutes)."
        )

    def _deliver(self, task: TaskView) -> None:
        if task.status != "succeeded" or not task.result:
            self.s.notifications.text(
                f"task:{task.id}", f"Could not make a document: {task.error or 'unknown error'}"
            )
            return
        try:
            self.queue_material(str(task.result["material_id"]), f"task:{task.id}")
        except AppError as exc:
            self.s.notifications.text(f"task:{task.id}", f"Could not send the document: {exc}")

    def queue_material(self, material_id: str, key: str) -> None:
        m = self.s.materials.show(material_id)
        if m.status != "valid" or not m.path:
            problems = len((m.validation or {}).get("problems", []) or [])
            self.s.notifications.text(
                key,
                f"The {m.kind.replace('_', ' ')} for {m.job_title} failed validation "
                f"({problems} problem(s)), so it was not sent. Details: jobradar materials show "
                f"{m.id}",
            )
            return
        self.s.notifications.document(
            key,
            m.path,
            f"{_slug(m.company)}-{_slug(m.job_title)}-{m.kind}.docx",
            DOCX,
            f"{m.kind.replace('_', ' ')} · {m.job_title} · {m.company}",
        )

    def _docs(self, ctx: _Ctx, args: str) -> None:
        job_id = self.s.runs.resolve_job(_need(args, "/docs <job id>"))
        rows = [m for m in self.s.materials.list_materials(job_id) if m.status == "valid"]
        latest: dict[str, Any] = {}
        for m in rows:
            latest.setdefault(m.kind, m)
        if not latest:
            ctx.say(f"No documents for this job yet. Make them with /materials {short(job_id)}")
            return
        for m in latest.values():
            self.queue_material(m.id, f"docs:{m.id}:{secrets.token_hex(4)}")
        ctx.say(f"Sending {len(latest)} document(s).")

    def _review(self, ctx: _Ctx, args: str) -> None:
        """JR-P1-01: the jobs matching couldn't settle, with what is missing."""
        rows = self.s.runs.list_jobs(PAGE, eligibility=["uncertain"], sort="priority",
                                     filters=JobFilters(statuses=("untracked",)))  # fmt: skip
        total = self.s.runs.job_counts().review
        if not rows:
            ctx.say("Nothing needs your review.")
            return
        lines = [f"{total} job(s) need your review. The first {len(rows)}:"]
        for j in rows:
            why = self.s.eligibility_review.explain(j.id)
            missing = why["missing"][0] if why["missing"] else why["recommended_action"]
            lines += [f"#{short(j.id)} {j.title} · {j.company}", f"  {missing}"]
        lines.append("Mark one: /canapply <id> [note] or /notforme <id> [note]")
        ctx.say("\n".join(lines))

    def _verdict(self, ctx: _Ctx, args: str, verdict: str) -> None:
        usage = (
            "/canapply <job id> [note]" if verdict == "eligible" else "/notforme <job id> [note]"
        )
        ref, _, note = _need(args, usage).partition(" ")
        job_id = self.s.runs.resolve_job(ref)
        self.s.eligibility_review.decide(ctx.actor, job_id, verdict, note.strip() or None)
        said = "you can apply" if verdict == "eligible" else "not for you"
        ctx.say(f"Noted: #{short(job_id)} is {said}. Undo with /undecide {short(job_id)}")

    def _undecide(self, ctx: _Ctx, args: str) -> None:
        job_id = self.s.runs.resolve_job(_need(args, "/undecide <job id>"))
        out = self.s.eligibility_review.undo(ctx.actor, job_id)
        ctx.say(f"Matching decides #{short(job_id)} again: {out['eligibility']}.")

    def _reviewed(self, ctx: _Ctx, args: str) -> None:
        job_id = self.s.runs.resolve_job(_need(args, "/reviewed <job id>"))
        latest: dict[str, Any] = {}
        for m in self.s.materials.list_materials(job_id):
            if m.status == "valid":
                latest.setdefault(m.kind, m)
        if not latest:
            ctx.say(f"No documents for this job yet. Make them with /materials {short(job_id)}")
            return
        for m in latest.values():
            self.s.materials.mark_reviewed(ctx.actor, m.id)
        names = ", ".join(k.replace("_", " ") for k in latest)
        ctx.say(
            f"Marked as reviewed: {names}. Apply assist will use these. "
            f"Start it with /assist {short(job_id)}"
        )

    def _assist(self, ctx: _Ctx, args: str) -> None:
        ref, _, rest = _need(args, "/assist <job id> [stop]").partition(" ")
        job_id = self.s.runs.resolve_job(ref)
        if rest.strip().lower() == "stop":
            ready = self.s.apply_assist.readiness(job_id)
            if ready.active is None:
                ctx.say("No apply assist for this job.")
                return
            view = self.s.apply_assist.stop(ctx.actor, ready.active.id)
            ctx.say(f"Apply assist stopped ({view.status}).")
            return
        ready = self.s.apply_assist.readiness(job_id)
        if ready.allowed and not ready.enabled:
            raise ValidationFailedError(
                "apply assist is off. Turn it on in Settings → Apply assist first."
            )
        r = self.s.apply_prep.review(job_id)
        if r.route == "manual":
            raise ValidationFailedError(r.route_note or "This job has no form to fill.")
        if r.blockers:
            raise ValidationFailedError(r.blockers[0])
        ref = uuid.UUID(r.job_id).hex
        if r.email is not None:
            # Approve on the phone only what the phone shows in full.
            whole = len(text := email_text(r)) <= 3900
            buttons = [[{"text": "Approve and save as a Gmail draft",
                         "callback_data": f"ap:{ref}:{r.fingerprint}"}]]  # fmt: skip
            ctx.say(text[:3900], buttons if r.email.accounts and whole else None)
            return
        ctx.say(
            review_text(r)[:3900],
            [[{"text": "Approve and open on my Mac",
               "callback_data": f"ap:{ref}:{r.fingerprint}"}]],
        )  # fmt: skip

    def _open_form(self, ctx: _Ctx, job_id: str, fingerprint: str) -> str:
        r = self.s.apply_prep.approve(ctx.actor, job_id, fingerprint)
        if r.email is not None:
            r = self.s.apply_prep.save_draft(ctx.actor, job_id)
            where = r.email.draft_in if r.email else "Gmail"
            ctx.say(
                f"The email for {r.title} at {r.company} is in the Drafts folder of "
                f"{where}, with your resume attached. {self.brand} never sends it: "
                "open Gmail, check it and press Send yourself. After that, tell me with "
                f"/submitted {r.job_id[:8]}"
            )
            return "Draft saved"
        view = self.s.apply_assist.start(ctx.actor, job_id)
        ctx.say(
            f"Opening the {view.ats.title()} application form for {view.job_title} at "
            f"{view.company} in a browser window on your Mac. I'll message you when it's "
            f"filled. {self.brand} never submits: you check the form and press Submit yourself."
        )
        return "Approved"

    def _answers(self, ctx: _Ctx, args: str) -> None:
        saved = self.s.answers.overview()
        lines = [f"• {a['question']}" + (f" ({a['country_code']})" if a["country_code"] else "")
                 + f": {a['answer'][:200]}" for a in saved["answers"]]  # fmt: skip
        ctx.say(
            "Your saved answers for application forms:\n" + "\n".join(lines)
            if lines
            else "You have no saved answers for application forms yet."
        )
        ctx.say("Add or change them on the Profile page in the web app.")

    def _submitted(self, ctx: _Ctx, args: str) -> None:
        ref, _, reference = _need(args, "/submitted <job id> [confirmation number]").partition(" ")
        view = self.s.tracker.record_submission(
            ctx.actor, self.s.runs.resolve_job(ref), reference=reference.strip() or None
        )
        said = f", reference {view.applied_reference}" if view.applied_reference else ""
        ctx.say(f"Recorded: you applied for {view.title} at {view.company}{said}.")

    # ---------------------------------------------------------------- tracker

    def _applications(self, ctx: _Ctx, args: str) -> None:
        status = args.strip().lower() or None
        if status and status not in JOB_STATUSES:
            raise ValidationFailedError("status must be one of: " + ", ".join(JOB_STATUSES))
        items = self.s.tracker.list(status, limit=30)
        if not items:
            ctx.say("Nothing tracked yet." if not status else f"No jobs are {status}.")
            return
        lines = [
            f"{a.status} · {a.title} · {a.company} · {_when(a.status_changed_at)}"
            f" #{short(a.job_id)}"
            for a in items
        ]
        ctx.say("\n".join(lines))

    # ------------------------------------------------------------------ email

    def _emails(self, ctx: _Ctx, args: str) -> None:
        arg = args.strip().lower()
        kinds = {"alert": "job_alert", "alerts": "job_alert", "received": "application_received"}
        review = "pending" if arg in ("review", "pending") else None
        view = {"action": "action", "todo": "action", "processed": "processed"}.get(arg)
        kind = None if review or view or not arg else kinds.get(arg, arg)
        items = self.s.gmail.messages(kind=kind, review=review, view=view, limit=15)
        if not items:
            ctx.say("No job emails yet." if not arg else "No emails match.")
            return
        lines = []
        for e in items:
            who = e.company_name or e.company_hint or e.sender_domain
            flag = {"review": " · to review", "action": " · needs action"}.get(e.view, "")
            if e.review_state == "auto":
                flag += f" · set to {e.auto_status}"
            lines.append(f"{_when(e.received_at)} · {e.kind} · {who}{flag} #{short(e.id)}")
        ctx.say("\n".join(lines))

    def email_card(self, email_id: str) -> tuple[str, Buttons]:
        e = self.s.gmail.get(email_id)
        lines = [f"{e.kind} ({e.confidence}) · {_when(e.received_at)}", f"From: {e.sender}",
                 f"Subject: {e.subject}"]  # fmt: skip
        if e.evidence:
            lines.append("Why: " + "; ".join(e.evidence))
        if e.job_title:
            lines.append(f"Job: {e.job_title} · {e.company_name} ({e.match_reason})")
        elif e.company_name:
            lines.append(f"Company: {e.company_name} (no single tracked job matched)")
        for lead in e.leads[:10]:
            extra = " · ".join(str(lead[k]) for k in ("company", "location") if lead.get(k))
            lines.append(f"• {lead.get('title')}" + (f" · {extra}" if extra else ""))
        buttons: Buttons = []
        hexid = e.id.replace("-", "")
        if e.review_state == "pending" and e.job_id and e.suggested_status:
            buttons.append([
                {"text": f"Mark {e.suggested_status}", "callback_data": f"em:{hexid}:a"},
                {"text": "Dismiss", "callback_data": f"em:{hexid}:d"},
            ])  # fmt: skip
        elif e.review_state == "pending":
            buttons.append([{"text": "Dismiss", "callback_data": f"em:{hexid}:d"}])
        elif e.review_state == "auto":
            lines.append(f"Set your tracker to {e.auto_status} automatically.")
            buttons.append([{"text": "Undo", "callback_data": f"em:{hexid}:u"}])
        if e.view == "action":
            lines.append(f"Needs your action. Mark it done: /email {short(e.id)} done")
        lines.append(f"#{short(e.id)}")
        return "\n".join(lines)[:3900], buttons

    def _email(self, ctx: _Ctx, args: str) -> None:
        usage = "/email <id> [yes|no|undo|done|kind <kind>|<status> <job id>]"
        parts = _need(args, usage).split()
        ref = parts[0]
        if len(parts) == 1:
            ctx.say(*self.email_card(ref))
            return
        action = parts[1].lower()
        if action in ("no", "dismiss"):
            self.s.gmail.dismiss(ctx.actor, ref)
            ctx.say("Dismissed.")
            return
        if action == "undo":
            self.s.gmail.undo(ctx.actor, ref)
            ctx.say("Undone. The email now waits for your decision.")
            return
        if action == "done":
            self.s.gmail.mark_done(ctx.actor, ref)
            ctx.say("Marked done.")
            return
        if action == "kind" and len(parts) == 3:
            changed = self.s.gmail.set_kind(ctx.actor, ref, parts[2].lower())
            ctx.say(f"Category changed to {changed.kind}.")
            return
        if action in ("yes", "accept"):
            view = self.s.gmail.accept(ctx.actor, ref, job_ref=parts[2] if len(parts) > 2 else None)
        elif action in JOB_STATUSES and len(parts) >= 3:
            view = self.s.gmail.accept(ctx.actor, ref, job_ref=parts[2], status=action)
        else:
            raise ValidationFailedError(f"Usage: {usage}")
        ctx.say(f"Done: {view.job_title} is now in your tracker.")

    def _gmail(self, ctx: _Ctx, args: str) -> None:
        if args.strip().lower() == "sync":
            if not self.s.gmail.is_connected():
                ctx.say("Gmail is not connected. Connect it on your computer first.")
                return
            task = self.s.worker.sync_mail_now(ctx.actor)
            ctx.say(f"Checking Gmail… (task {task.id[:8]})")
            return
        st = self.s.gmail.status()
        lines = []
        for a in self.s.gmail.accounts() or [st]:
            lines.append(f"Gmail: {a.status}" + (f" ({a.email})" if a.email else ""))
            if a.last_sync_at:
                lines.append(f"Last check: {_when(a.last_sync_at)}, {a.last_sync_count} new")
            if a.last_error:
                lines.append(f"Problem: {a.last_error}")
        lines.append(f"To review: {st.pending_review}")
        ctx.say("\n".join(lines))

    # -------------------------------------------------------------- schedules

    def _schedules(self, ctx: _Ctx, args: str) -> None:
        items = self.s.schedules.all()
        if not items:
            ctx.say("No schedules. Add one: /schedule add every_6_hours Job search")
            return
        for sc in items:
            hexid = sc.id.replace("-", "")
            state = "on" if sc.enabled else "paused"
            text = (
                f"{sc.name} ({sc.kind.replace('_', ' ')})\n{sc.cron} {sc.timezone} · {state}\n"
                f"Next: {_when(sc.next_run_at) if sc.next_run_at else '-'} · #{short(sc.id)}"
            )
            toggle = ("Pause", "p") if sc.enabled else ("Resume", "r")
            ctx.say(text, [[{"text": toggle[0], "callback_data": f"sc:{hexid}:{toggle[1]}"}]])

    def _schedule(self, ctx: _Ctx, args: str) -> None:
        usage = (
            "/schedule add <preset|'cron'> [name]  ·  /schedule pause|resume|delete <id>\n"
            "Presets: " + ", ".join(PRESETS)
        )
        verb, _, rest = args.partition(" ")
        verb = verb.lower()
        if verb == "add":
            spec, name = _cron_and_name(rest)
            if not spec:
                ctx.say(usage)
                return
            kind = "company_discovery" if "discover" in name.lower() else "pipeline"
            sc = self.s.schedules.create(ctx.actor, name or "Job search", kind, spec)
            ctx.say(f"Added '{sc.name}' ({sc.cron}, {sc.timezone}). Next: {_when(sc.next_run_at)}")
        elif verb in ("pause", "resume"):
            sid = self.s.schedules.resolve(_need(rest, usage))
            sc = self.s.schedules.set_enabled(ctx.actor, sid, verb == "resume")
            ctx.say(f"'{sc.name}' is {'on' if sc.enabled else 'paused'}.")
        elif verb == "delete":
            sid = self.s.schedules.resolve(_need(rest, usage))
            self.s.schedules.delete(ctx.actor, sid)
            ctx.say("Schedule deleted.")
        else:
            ctx.say(usage)

    # -------------------------------------------------------------- companies

    def _companies(self, ctx: _Ctx, args: str) -> None:
        status = args.strip().lower() or "suggested"
        items = self.s.discovery.list_companies(status, 15)
        if not items:
            ctx.say(f"No {status} companies.")
            return
        ctx.say(f"{status.title()} companies:")
        for c in items[:10]:
            ctx.say(*self.company_card(c.id))

    def _company(self, ctx: _Ctx, args: str) -> None:
        cid = self.s.discovery.resolve_company(_need(args, "/company <company id>"))
        ctx.say(*self.company_card(cid))

    def company_card(self, company_id: str) -> tuple[str, Buttons]:
        d = self.s.discovery.show(company_id)
        c = d.company
        boards = ", ".join(f"{b.ats}:{b.board_token}" for b in d.boards[:3]) or "no job board yet"
        text = f"{c.name} · {c.status}\n{c.domain or 'no website'} · {boards}\n#{short(c.id)}"
        hexid = c.id.replace("-", "")
        rows: Buttons = [
            [
                {"text": "Approve", "callback_data": f"co:{hexid}:approved"},
                {"text": "Priority", "callback_data": f"co:{hexid}:priority"},
                {"text": "Watch", "callback_data": f"co:{hexid}:watch"},
            ],
            [
                {"text": "Not relevant", "callback_data": f"co:{hexid}:rejected"},
                {"text": "Block", "callback_data": f"co:{hexid}:blocked"},
            ],
        ]
        return text, rows

    def _decide(self, ctx: _Ctx, cmd: str, args: str, key: str | None = None) -> None:
        status = {"approve": "approved", "block": "blocked", "reject": "rejected"}.get(cmd, cmd)
        tokens = _need(args, f"/{cmd} <company id> [more ids]").split()
        refs = [t for t in tokens if _ID_TOKEN.match(t)]
        reason = " ".join(t for t in tokens if not _ID_TOKEN.match(t)).strip()
        if not refs:
            raise ValidationFailedError(f"Usage: /{cmd} <company id> [more ids]")
        reason_arg = (reason or "not_relevant") if status == "rejected" else None
        if len(refs) == 1:
            cid = self.s.discovery.resolve_company(refs[0])
            result = self.s.discovery.decide(
                ctx.actor, cid, status, reason=reason_arg, idempotency_key=key
            )
            ctx.say(f"{result.company.name} is now {result.company.status}.")
            return
        # JR-P1-04: several ids at once; each one is reported, failures don't stop the rest
        ids: list[str] = []
        failed: list[str] = []
        for ref in refs[:50]:
            try:
                ids.append(self.s.discovery.resolve_company(ref))
            except AppError as exc:
                failed.append(f"{ref}: {exc}")
        lines = []
        if ids:
            bulk = self.s.discovery.decide_many(
                ctx.actor, ids, status, reason=reason_arg, idempotency_key=key
            )
            lines.append(
                f"{bulk.applied} now {status}, {bulk.unchanged} already {status}, "
                f"{bulk.failed + len(failed)} failed."
            )
            failed += [f"#{short(r.id)}: {r.error}" for r in bulk.results if not r.ok]
        lines += failed[:10]
        ctx.say("\n".join(lines))

    def _add_company(self, ctx: _Ctx, args: str) -> None:
        url = _need(args, "/addcompany <careers page url>")
        item = self.s.discovery.add_seed(ctx.actor, url)
        ctx.say(
            f"Added {item.name} ({item.status}). The next company discovery checks its job "
            f"board. #{short(item.id)}"
        )

    def _discover(self, ctx: _Ctx, args: str) -> None:
        self.s.worker.discover_now(ctx.actor)
        ctx.say("Company discovery started. I'll send a summary when it finishes.")

    # ------------------------------------------------------------ preferences

    def _prefs(self, ctx: _Ctx, args: str) -> None:
        verb, _, rest = args.partition(" ")
        if verb.lower() == "set":
            path, _, value = rest.strip().partition(" ")
            if not path or not value:
                ctx.say("Usage: /prefs set <path> <value>, e.g. /prefs set alerts.min_priority 75")
                return
            view = self.s.preferences.set_value(ctx.actor, path, value)
            ctx.say(f"Saved {path} (revision {view.revision}). Open jobs were re-scored.")
            return
        p = self.s.preferences.current().prefs
        lines = [
            "Preferences (change: /prefs set <path> <value>)",
            f"alerts.enabled {p.alerts.enabled} · alerts.min_priority {p.alerts.min_priority:g}"
            f" · alerts.max_per_run {p.alerts.max_per_run}",
            f"freshness.flag_days {p.freshness.flag_days} · "
            f"freshness.exclude_days {p.freshness.exclude_days}",
            f"experience: {p.experience.model_dump(mode='json')}",
            f"roles: {', '.join(list(p.roles.families)[:8])}",
            "Salary and profile values are not shown in chat; use the web page or CLI.",
        ]
        ctx.say("\n".join(lines))

    # ---------------------------------------------------------------- exports

    def _sheet(self, ctx: _Ctx, args: str) -> None:
        result = self.s.exports.export(ctx.actor, "xlsx", ExportFilters())
        self.s.notifications.document(
            f"sheet:{result.id}", result.rel_path, "jobradar-jobs.xlsx", XLSX,
            f"{result.rows} ranked jobs",
        )  # fmt: skip
        ctx.say("Preparing the spreadsheet…")

    def _roundup(self, ctx: _Ctx, args: str) -> None:
        usage = "/roundup [now | on | off | every <hours> | min <score> | reminders on|off]"
        word, _, rest = args.strip().lower().partition(" ")
        service = self.s.round_up
        if word == "now":
            if service.send() is None:
                ctx.say("Nothing new to tell you right now.")
            return
        if word in ("on", "off"):
            service.update({"enabled": word == "on"})
        elif word in ("every", "min"):
            number = rest.split(" ", 1)[0].rstrip("h")
            if not number.isdigit():
                raise ValidationFailedError(f"Usage: {usage}")
            service.update({"every_hours" if word == "every" else "min_score": int(number)})
        elif word == "reminders" and rest in ("on", "off"):
            service.update({"reminders": rest == "on"})
        elif word:
            raise ValidationFailedError(f"Usage: {usage}")
        s = service.settings()
        quiet = (f", quiet {s.quiet_start:%H:%M} to {s.quiet_end:%H:%M}"
                 if s.quiet_start and s.quiet_end else "")  # fmt: skip
        ctx.say(
            f"Job round-up: every {s.every_hours} hours, matches of {s.min_score} or more{quiet}, "
            f"reminders {'on' if s.reminders else 'off'}."
            if s.enabled
            else "Job round-up is off. New matches come after each search instead."
        )
        if not word:
            ctx.say(f"Change it: {usage}")

    def _add_source(self, ctx: _Ctx, args: str) -> None:
        """Check first; "add" after the link adds it, with a company name when needed."""
        url, _, rest = _need(args, "/addsource <link> [add] [company]").partition(" ")
        word, _, company = rest.strip().partition(" ")
        if rest and word.lower() != "add":
            raise ValidationFailedError("Usage: /addsource <link> [add] [company]")
        if word:
            found = self.s.own_sources.add(ctx.actor, url, company=company.strip() or None)
            ctx.say(f"Added {found.name}. {found.note or 'The next job search reads it.'}")
            return
        found = self.s.own_sources.check(url)
        lines = [f"{SOURCE_LEVEL[found.level]}. {found.message}"]
        lines += [f"- {j.title}, {j.company}" for j in found.sample[:3]]
        if found.level in ("fully", "partly"):
            lines.append(f"{found.jobs} jobs now. To add it: /addsource {url} add")
        elif found.needs_company:
            lines.append(f"To add it: /addsource {url} add <company name>")
        elif found.kind == "job":
            lines.append("To add this job, send me its link.")
        ctx.say("\n".join(lines))

    def _feeds(self, ctx: _Ctx, args: str) -> None:
        verb, _, ref = args.strip().lower().partition(" ")
        feeds = self.s.own_sources.list_feeds()
        if verb:
            if verb not in ("pause", "resume", "remove") or not ref.strip():
                raise ValidationFailedError("Usage: /feeds [pause | resume | remove <id>]")
            hits = [f for f in feeds if f.id.startswith(ref.strip().lstrip("#"))]
            if len(hits) != 1:
                raise ValidationFailedError("No single feed has that id. Send /feeds to see them.")
            if verb == "remove":
                name = self.s.own_sources.remove(ctx.actor, hits[0].id)
                ctx.say(f"Removed {name}. Jobs it already brought stay.")
                return
            view = self.s.own_sources.set_paused(ctx.actor, hits[0].id, verb == "pause")
            ctx.say(f"{view.name} is {'paused' if view.paused else 'on'}.")
            return
        if not feeds:
            ctx.say("You haven't added a job feed. Try /addsource <link>.")
            return
        lines = []
        for f in feeds:
            state = "paused" if f.paused else f.last_error or (
                "not read yet" if f.last_job_count is None else f"{f.last_job_count} jobs last time"
            )  # fmt: skip
            lines.append(f"#{short(f.id)} {f.name}: {state}")
        lines.append("Change: /feeds pause <id>, /feeds resume <id>, /feeds remove <id>")
        ctx.say("\n".join(lines))

    def _ai(self, ctx: _Ctx, args: str) -> None:
        """Status and switching. Keys and the first yes to what is sent stay on the web
        page: a key must never sit in a chat history."""
        word, _, rest = args.strip().lower().partition(" ")
        if word and (word != "use" or not rest):
            raise ValidationFailedError("Usage: /ai [use local | use <provider>]")
        view = self.s.ai.use(ctx.actor, rest.strip()) if word else self.s.ai.view()
        lines = [f"In use: {view.label}."]
        for p in view.providers:
            if not p.has_key and not p.model:
                continue
            state = "on" if p.active else "off"
            lines.append(
                f"{p.name}: {state}, {p.used.tokens:,} of {p.monthly_token_limit:,} "
                "tokens this month" + (f". Last test: {p.last_error}" if p.last_error else "")
            )
        if not word:
            lines.append("Switch: /ai use local, or /ai use claude. Add a key in Settings, AI.")
        ctx.say("\n".join(lines))

    def _unlink(self, ctx: _Ctx, args: str) -> None:
        self.s.telegram.unlink(ctx.actor)
        ctx.say(
            f"Unlinked. This chat no longer has access. Pair again from {self.brand} to relink."
        )

    # -------------------------------------------------------------- callbacks

    def _callback(self, cq: dict[str, Any]) -> list[Action]:
        sender = cq.get("from") or {}
        user_id, cid = sender.get("id"), str(cq.get("id") or "")
        message = cq.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        data = str(cq.get("data") or "")[:64]
        linked = self.s.telegram.linked()
        if linked is None or user_id != linked.user_id or not isinstance(chat_id, int):
            return [Action("answer", callback_id=cid, text=STRANGER_REPLY)]
        ctx = _Ctx(chat_id, int(user_id), Actor(ActorKind.TELEGRAM, str(user_id)))
        note = ""
        try:
            note = self._button(ctx, data, f"tg:{cid}")
        except AppError as exc:
            note = _friendly(exc)[:190]
        return [Action("answer", callback_id=cid, text=note), *ctx.out]

    def _button(self, ctx: _Ctx, data: str, key: str) -> str:
        parts = data.split(":")
        kind = parts[0]
        capabilities.ensure_offered(capabilities.for_telegram_button(kind), self.mode)
        if kind == "st" and len(parts) == 3 and parts[2] in JOB_STATUSES:
            job = _hex_uuid(parts[1])
            change = self.s.tracker.set_status(ctx.actor, job, parts[2], idempotency_key=key)
            return f"{change.application.status}" + ("" if change.changed else " (no change)")
        if kind == "why" and len(parts) == 2:
            ctx.say(self.explain(_hex_uuid(parts[1])))
            return ""
        if kind == "mat" and len(parts) == 2:
            self.generate(ctx, _hex_uuid(parts[1]))
            return "Generating…"
        if kind == "co" and len(parts) == 3 and parts[2] in COMPANY_DECISIONS:
            cid = _hex_uuid(parts[1])
            result = self.s.discovery.decide(
                ctx.actor, cid, parts[2],
                reason="not_relevant" if parts[2] == "rejected" else None,
                idempotency_key=key,
            )  # fmt: skip
            return f"{result.company.name}: {result.company.status}"
        if kind == "sc" and len(parts) == 3 and parts[2] in ("p", "r"):
            sc = self.s.schedules.set_enabled(ctx.actor, _hex_uuid(parts[1]), parts[2] == "r")
            return f"{sc.name}: {'on' if sc.enabled else 'paused'}"
        if kind in ("in", "ic") and len(parts) == 2:
            url = self._pending_urls.pop(parts[1], None)
            if url is None:
                return "That link expired. Paste it again."
            if kind == "ic":
                item = self.s.discovery.add_seed(ctx.actor, url)
                ctx.say(f"Watching {item.name} ({item.status}). #{short(item.id)}")
                return "Added"
            added = self.s.intake.from_url(ctx.actor, url)
            if added.job_id:
                ctx.say(*self.job_card(str(added.job_id)))
            else:
                ctx.say("I couldn't read a job from that page.")
            return "Done"
        if kind == "em" and len(parts) == 3 and parts[2] in ("a", "d", "u"):
            ref = _hex_uuid(parts[1])
            if parts[2] == "u":
                view = self.s.gmail.undo(ctx.actor, ref)
                return f"Undone. {view.job_title or 'The job'} is back as it was."[:190]
            if parts[2] == "d":
                self.s.gmail.dismiss(ctx.actor, ref)
                return "Dismissed"
            view = self.s.gmail.accept(ctx.actor, ref)
            return f"{view.job_title}: {view.suggested_status}"[:190]
        if kind == "ap" and len(parts) == 3:
            return self._open_form(ctx, _hex_uuid(parts[1]), parts[2])
        if kind == "sb" and len(parts) == 3 and parts[2] in ("y", "n"):
            job = _hex_uuid(parts[1])
            if parts[2] == "n":
                return "Okay, it stays as it is."
            app = self.s.tracker.record_submission(ctx.actor, job, via="form", idempotency_key=key)
            ctx.say(f"Marked as applied: {app.title} at {app.company}. If you got a "
                    f"confirmation number, send /submitted {short(job)} <number>")  # fmt: skip
            return "Marked as applied"
        return "This button is no longer valid."


# ------------------------------------------------------------------ helpers


def review_text(r: Any) -> str:
    """The review page as one message: every value, its source, and what stays blank."""
    docs = {d.id: d.name for d in (*r.resumes, *r.cover_letters)}
    lines = [f"Check your application: {r.title} at {r.company}", "",
             f"Resume: {docs.get(r.resume_id, 'none')}",
             f"Cover letter: {docs.get(r.cover_letter_id, 'none')}"]  # fmt: skip
    lines += [f"{i.question}: {i.value}" for i in r.fields if i.value]
    answered = [i for i in (*r.questions, *r.if_asked) if i.value]
    if answered:
        lines += ["", "Answers:" if r.questions_known else "If the form asks:"]
        lines += [f"• {i.question[:150]}: {i.value[:300]}" for i in answered]
    blank = [i for i in r.questions if not i.value]
    if blank:
        lines += ["", "Left for you in the form:"]
        lines += [f"• {i.question[:150]}" + (" (required)" if i.required else "") for i in blank]
    if not r.questions_known:
        lines += ["", "This form doesn't publish its questions, so others may come up."]
    lines += ["", "Change anything in the web app: the job, then Application & resume."]
    return "\n".join(lines)


def email_text(r: Any) -> str:
    """The application email as one message."""
    e = r.email
    chosen = next(a for a in e.addresses if a.email == e.to)
    lines = [f"Check your application email: {r.title} at {r.company}", "",
             f"To: {e.to}", chosen.why]  # fmt: skip
    if chosen.warning:
        lines.append(chosen.warning)
    lines += [f"Subject: {e.subject}", f"Attached: {e.attachment}", "", e.body, ""]
    if not e.accounts:
        lines.append("No Gmail account lets me save drafts, so copy this and attach your resume.")
    lines.append("Change anything in the web app: the job, then Application & resume.")
    return "\n".join(lines)


def _friendly(exc: AppError) -> str:
    text = str(exc) or "That didn't work."
    return text[0].upper() + text[1:] if text else text


def _need(args: str, usage: str) -> str:
    if not args.strip():
        raise ValidationFailedError(f"Usage: {usage}")
    return args.strip()


def _int(text: str, *, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(text.strip())))
    except ValueError:
        return default


def _hex_uuid(value: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValidationFailedError("This button is no longer valid.")
    return f"{value[:8]}-{value[8:12]}-{value[12:16]}-{value[16:20]}-{value[20:]}"


def _score(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f}"


def _when(value: datetime | None) -> str:
    if value is None:
        return "-"
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    return value.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %H:%M IST")


def _safe_url(url: str | None) -> str | None:
    if url and re.match(r"^https?://[^\s]{4,2000}$", url):
        return url
    return None


def _slug(text: str) -> str:
    keep = "".join(ch if ch.isalnum() else "-" for ch in text)[:40]
    return "-".join(p for p in keep.split("-") if p) or "file"


def _cron_and_name(rest: str) -> tuple[str, str]:
    """`'0 9 * * *' Morning` or `every_6_hours Job search`."""
    rest = rest.strip()
    m = re.match(r"^['\"]([^'\"]{1,100})['\"]\s*(.*)$", rest)
    if m:
        return m.group(1), m.group(2).strip()
    spec, _, name = rest.partition(" ")
    return spec, name.strip()


def material_path(data_dir: Path, rel: str) -> Path | None:
    """A stored file under data/, or None if the path escapes it."""
    root = data_dir.resolve()
    path = (data_dir / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return path
