"""The official bot (SaaS): webhook updates in, actions out (TELEGRAM_BOT_SPECIFICATION §2).

Like :class:`~jobradar.interfaces.telegram.handlers.Dispatcher`, it never talks to
Telegram itself: :meth:`OfficialDispatcher.handle` turns one update into actions, and the
webhook route performs them. This first step links accounts and unlinks them; the
command set of the personal bot moves over per account in the next step (M5.5b).

Rules:
* private chats only; the bot leaves groups and channels;
* a stranger can only present a link token, which links nothing until the same
  Telegram user presses Confirm;
* every button press is answered, and a second press of a used button changes nothing.
"""

from __future__ import annotations

from typing import Any

import structlog

from jobradar.application.auth import RateLimitedError
from jobradar.application.telegram_links import TelegramLinkService
from jobradar.interfaces.telegram.handlers import Action
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)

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
    ("start", "Connect or say hello"),
    ("help", "What this bot does"),
    ("disconnect", "Stop using this chat"),
]
HELP = (
    "{brand} sends your job alerts here.\n"
    "/help - this message\n"
    "/disconnect - stop using this chat\n"
    "More commands are on the way; until then, the web app has everything."
)


class OfficialDispatcher:
    def __init__(self, links: TelegramLinkService, brand: str) -> None:
        self.links = links
        self.brand = brand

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
