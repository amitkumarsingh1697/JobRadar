"""The official bot (SaaS): webhook updates in, actions out (TELEGRAM_BOT_SPECIFICATION §2).

Like :class:`~jobradar.interfaces.telegram.handlers.Dispatcher`, it never talks to
Telegram itself: :meth:`OfficialDispatcher.handle` turns one update into actions, and the
webhook route performs them. This first step links accounts and unlinks them; the
step links accounts; M5.5b adds `/top`, `/saved` and alert delivery (:class:`OfficialDelivery`).

Rules:
* private chats only; the bot leaves groups and channels;
* a stranger can only present a link token, which links nothing until the same
  Telegram user presses Confirm;
* every button press is answered, and a second press of a used button changes nothing.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import structlog

from jobradar.application.auth import RateLimitedError
from jobradar.application.notifications import NotificationService
from jobradar.application.search import SearchService
from jobradar.application.telegram_links import TelegramLinkService
from jobradar.domain.job_filter import JobFilter
from jobradar.infrastructure.db.scope import user_scope
from jobradar.infrastructure.telegram.client import BotApi, TelegramError
from jobradar.interfaces.telegram.handlers import Action
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
SEND_GAP_S = 1.05  # about one message a second per chat

NOT_LINKED = (
    "To connect, open {brand} → Settings → Telegram and press Connect. "
    "The link works once, for 10 minutes."
)
LINK_INVALID = "This link isn't valid or was already used. Create a new one in {brand}."
LINK_EXPIRED = "This link expired. Create a new one in {brand} → Settings → Telegram."
LINKED_ELSEWHERE = (
    "This Telegram account is connected to another {brand} account. "
    "Send /disconnect here first, then open the link again."
)
COMMANDS: list[tuple[str, str]] = [
    ("top", "Your best open matches: /top 10"),
    ("saved", "Jobs you saved"),
    ("start", "Connect or say hello"),
    ("help", "What this bot does"),
    ("disconnect", "Stop using this chat"),
]
HELP = (
    "{brand} sends your job alerts here.\n"
    "/top - your best open matches (/top 10 for more)\n"
    "/saved - jobs you saved\n"
    "/disconnect - stop using this chat\n"
    "Everything else is in the web app."
)
TOP_DEFAULT, TOP_MAX = 5, 10


class OfficialDispatcher:
    def __init__(
        self, links: TelegramLinkService, brand: str, search: SearchService | None = None
    ) -> None:
        self.links = links
        self.brand = brand
        self.search = search

    def handle(self, update: dict[str, Any]) -> tuple[list[Action], str]:
        """Actions to perform and a short outcome for the update log."""
        try:
            if isinstance(update.get("message"), dict):
                return self._message(update["message"])
            if isinstance(update.get("callback_query"), dict):
                return self._callback(update["callback_query"])
            member = update.get("my_chat_member")
            if isinstance(member, dict):
                chat = member.get("chat") or {}
                if chat.get("type") != "private" and isinstance(chat.get("id"), int):
                    return [Action("leave", chat["id"])], "left_group"
            return [], "ignored"
        except RateLimitedError:
            return [], "rate_limited"
        except Exception as exc:  # one bad update never breaks the webhook
            log.error("telegram.official_failed", error=redact(f"{type(exc).__name__}: {exc}"))
            return [], "failed"

    def _say(self, chat_id: int, text: str, buttons: Any = None) -> Action:
        return Action("send", chat_id, text.format(brand=self.brand), buttons)

    # -------------------------------------------------------------- messages

    def _message(self, msg: dict[str, Any]) -> tuple[list[Action], str]:
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        chat_id, tg_user = chat.get("id"), sender.get("id")
        if not isinstance(chat_id, int) or not isinstance(tg_user, int):
            return [], "ignored"
        if chat.get("type") != "private":
            return [
                self._say(chat_id, "{brand} works in private chats only."),
                Action("leave", chat_id),
            ], "left_group"
        if sender.get("is_bot"):
            return [], "ignored"
        text = str(msg.get("text") or "").strip()[:4000]
        head, _, rest = text.partition(" ")
        cmd = head[1:].split("@", 1)[0].lower() if head.startswith("/") else ""
        if cmd == "start" and rest.strip():
            return self._claim(chat_id, tg_user, sender, rest.strip())
        account = self.links.touch(tg_user)
        if account is None:
            return [self._say(chat_id, NOT_LINKED)], "not_linked"
        if cmd in ("disconnect", "unlink"):
            buttons = [
                [
                    {"text": "Disconnect", "callback_data": "lk:off"},
                    {"text": "Keep", "callback_data": "lk:keep"},
                ]
            ]
            return [
                self._say(chat_id, "Stop sending {brand} messages to this chat?", buttons)
            ], "disconnect_asked"
        if cmd == "start":
            return [self._say(chat_id, "You're connected. " + HELP)], "start"
        if cmd in ("top", "saved") and (search := self.search) is not None:
            with user_scope(account):
                text = _top(search, rest) if cmd == "top" else _saved(search)
            return [Action("send", chat_id, text)], cmd
        return [self._say(chat_id, HELP)], "help"

    def _claim(
        self, chat_id: int, tg_user: int, sender: dict[str, Any], code: str
    ) -> tuple[list[Action], str]:
        name = " ".join(
            str(sender.get(k) or "") for k in ("first_name", "last_name") if sender.get(k)
        )
        result = self.links.claim(code[:80], tg_user, chat_id, name)
        if result.outcome == "confirm" and result.token_id:
            buttons = [
                [
                    {"text": "Confirm", "callback_data": f"lk:ok:{result.token_id}"},
                    {"text": "Cancel", "callback_data": f"lk:no:{result.token_id}"},
                ]
            ]
            hint = result.account_hint or "your account"
            text = f"Connect this Telegram account to the {self.brand} account {hint}?"
            return [Action("send", chat_id, text, buttons)], "link_claimed"
        if result.outcome == "already_linked":
            return [self._say(chat_id, "This chat is already connected. " + HELP)], "linked"
        if result.outcome == "expired":
            return [self._say(chat_id, LINK_EXPIRED)], "link_expired"
        if result.outcome == "linked_elsewhere":
            return [self._say(chat_id, LINKED_ELSEWHERE)], "linked_elsewhere"
        return [self._say(chat_id, LINK_INVALID)], "link_invalid"

    # --------------------------------------------------------------- buttons

    def _callback(self, query: dict[str, Any]) -> tuple[list[Action], str]:
        callback_id = str(query.get("id") or "")
        sender = query.get("from") or {}
        message = query.get("message") or {}
        chat = message.get("chat") or {}
        tg_user, chat_id = sender.get("id"), chat.get("id")
        message_id = message.get("message_id")
        if not isinstance(tg_user, int) or not isinstance(chat_id, int) or not callback_id:
            return [], "ignored"
        answer = Action("answer", chat_id, "", callback_id=callback_id)
        if chat.get("type") != "private":
            return [answer], "ignored"
        parts = str(query.get("data") or "").split(":")
        if parts[0] != "lk" or len(parts) < 2:
            return [answer], "ignored"

        def edit(text: str) -> Action:
            mid = message_id if isinstance(message_id, int) else None
            if mid is None:
                return self._say(chat_id, text)
            return Action("edit", chat_id, text.format(brand=self.brand), message_id=mid)

        verb = parts[1]
        if verb in ("ok", "no") and len(parts) == 3:
            if verb == "no":
                self.links.cancel(parts[2], tg_user)
                return [answer, edit("Not connected. Nothing changed.")], "link_cancelled"
            result = self.links.confirm(parts[2], tg_user)
            if result.outcome == "linked":
                out = [
                    answer,
                    edit(
                        "Connected. You'll get {brand} alerts here as set in "
                        "Settings → Notifications. /help"
                    ),
                ]
                if result.replaced_chat_id is not None:
                    out.append(
                        self._say(
                            result.replaced_chat_id,
                            "Your {brand} account was connected to another "
                            "Telegram account, so this chat gets nothing more.",
                        )
                    )
                return out, "linked"
            if result.outcome == "expired":
                return [answer, edit(LINK_EXPIRED)], "link_expired"
            if result.outcome == "linked_elsewhere":
                return [answer, edit(LINKED_ELSEWHERE)], "linked_elsewhere"
            return [answer, edit(LINK_INVALID)], "link_invalid"
        if verb == "off":
            done = self.links.disconnect(tg_user)
            text = (
                "Disconnected. To connect again, open {brand} → Settings → Telegram."
                if done
                else "This chat isn't connected."
            )
            return [answer, edit(text)], "unlinked" if done else "not_linked"
        if verb == "keep":
            return [answer, edit("Still connected.")], "kept"
        return [answer], "ignored"


def _top(search: SearchService, arg: str) -> str:
    n = max(1, min(int(arg) if arg.strip().isdigit() else TOP_DEFAULT, TOP_MAX))
    page = search.search(JobFilter(), limit=n)
    if not page.items:
        return "No open matches yet. Check Profile and Search preferences in the web app."
    return "Your best open matches:\n\n" + "\n\n".join(job_line(c) for c in page.items)


def _saved(search: SearchService) -> str:
    page = search.saved_jobs(limit=10)
    if not page.items:
        return "You haven't saved any jobs yet."
    return "Saved jobs:\n\n" + "\n\n".join(job_line(c) for c in page.items)


def job_line(card: dict[str, Any]) -> str:
    """One job in a bot message: title, employer, match, link (no ids)."""
    employer = (card.get("employer") or {}).get("name") or "Unknown employer"
    match = card.get("match") or {}
    band = f" · {match['band']} match" if match.get("band") else ""
    url = f"\n{card['url']}" if card.get("url") else ""
    return f"{card.get('title') or 'Untitled job'} — {employer}{band}{url}"


class OfficialDelivery:
    """Sends each linked account's waiting Telegram messages through the official bot.

    The server runs :meth:`run_once` every few seconds (SaaS only). Messages are read
    and marked inside each account's scope; Telegram's limits are kept: about one
    message a second per chat, and a 429 makes the whole round wait.
    """

    def __init__(
        self,
        links: TelegramLinkService,
        notifications: NotificationService,
        search: SearchService,
        api: Callable[[], BotApi],
        *,
        per_user: int = 10,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.links, self.notifications, self.search = links, notifications, search
        self._api, self._per_user, self._sleep = api, per_user, sleep

    def run_once(self) -> int:
        targets = self.links.outbox()
        if not targets:
            return 0
        api = self._api()
        sent = 0
        try:
            for uid, chat_id in targets:
                with user_scope(uid):
                    done, stop = self._account(api, uid, chat_id)
                sent += done
                if stop:
                    break
        finally:
            api.close()
        return sent

    def _account(self, api: BotApi, uid: Any, chat_id: int) -> tuple[int, bool]:
        sent = 0
        for note in self.notifications.pending(self._per_user):
            try:
                if note.kind == "job_alert":
                    card = self.search.detail(str(note.payload.get("job_id")))
                    api.send_message(chat_id, "New match\n" + job_line(card))
                elif note.kind == "text":
                    api.send_message(
                        chat_id, str(note.payload.get("text") or "")[:4000],
                        entities=note.payload.get("entities"),
                    )  # fmt: skip
                else:  # files go to the web app in SaaS
                    self.notifications.mark_failed(note.id, "not sent by the official bot",
                                                   final=True)  # fmt: skip
                    continue
            except TelegramError as exc:
                if exc.code == 429:
                    self.notifications.defer(note.id, exc.retry_after or 5)
                    return sent, True
                if exc.code in (400, 403):  # blocked, or the chat is gone
                    self.links.set_delivery(uid, "blocked" if exc.code == 403 else "chat_not_found")
                    self.notifications.mark_failed(note.id, exc.description, final=True)
                    return sent, False
                self.notifications.mark_failed(note.id, exc.description, 30)
                continue
            except Exception as exc:  # e.g. the job was removed: never retry forever
                self.notifications.mark_failed(note.id, redact(type(exc).__name__), final=True)
                continue
            self.notifications.mark_sent(note.id)
            sent += 1
            self._sleep(SEND_GAP_S)
        return sent, False
