"""The Telegram polling loop: the only place that holds the decrypted bot token.

It runs on a daemon thread inside the server process. Every few seconds it checks the
stored configuration version, so a new, rotated or removed token takes effect without a
restart (hot reload). Between long polls it sends the notification outbox at no more
than one message per second, honouring Telegram's 429 retry delays.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import structlog

from jobradar.application.notifications import NotificationView
from jobradar.bootstrap import Services
from jobradar.infrastructure.telegram.client import BotApi, TelegramError
from jobradar.interfaces.telegram.handlers import Action, Dispatcher, commands_for, material_path
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
SEND_GAP_S = 1.05  # Telegram: about one message per second per chat


class TelegramBotRunner:
    def __init__(
        self,
        services: Services,
        *,
        api_factory: Callable[[str], BotApi] | None = None,
        poll_timeout_s: int = 25,
        idle_s: float = 5.0,
    ) -> None:
        self.s = services
        self._api_factory = api_factory or (
            lambda token: BotApi(token, base_url=services.settings.telegram_api_base)
        )
        self._poll_timeout = poll_timeout_s
        self._idle = idle_s
        self.dispatcher = Dispatcher(services)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._api: BotApi | None = None
        self._version = -1
        self._offset: int | None = None
        self._last_send = 0.0

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="jr-telegram", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self._poll_timeout + 5)
        self._close()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if not self.step():
                    self._stop.wait(self._idle)
            except Exception as exc:  # the loop must survive anything
                log.error("telegram.loop_failed", error=redact(f"{type(exc).__name__}: {exc}"))
                self._stop.wait(self._idle)

    # ------------------------------------------------------------------ step

    def step(self) -> bool:
        """One cycle. Returns True when the bot is polling (it already waited)."""
        if not self._ensure_connected():
            return False
        api = self._api
        if api is None:
            return False
        try:
            updates = api.get_updates(self._offset, self._poll_timeout)
        except TelegramError as exc:
            self._on_error(exc)
            return False
        self.s.telegram.set_runtime_status("connected")
        for update in updates:
            uid = update.get("update_id")
            if isinstance(uid, int):
                self._offset = uid + 1
            for action in self.dispatcher.handle(update):
                self._perform(action)
        self.flush_outbox()
        return True

    def _ensure_connected(self) -> bool:
        version = self.s.telegram.config_version()
        if version == self._version and self._api is not None:
            return True
        if version == self._version:  # same config, but it failed: stay idle
            return False
        self._close()
        self._version = version
        runtime = self.s.telegram.runtime_token()
        if runtime is None:
            return False
        api = self._api_factory(runtime.token)
        try:
            me = api.get_me()
            if runtime.bot_id and me.id != runtime.bot_id:
                self.s.telegram.set_runtime_status("invalid_token", "Token belongs to another bot.")
                api.close()
                return False
            api.delete_webhook()  # polling does not work while a webhook is set
            api.set_my_commands(commands_for(self.s.settings.mode))
        except TelegramError as exc:
            api.close()
            self._on_error(exc)
            return False
        self._api = api
        self._offset = None
        self.s.telegram.set_runtime_status("connected")
        log.info("telegram.connected", bot=me.username)
        return True

    def _on_error(self, exc: TelegramError) -> None:
        if exc.code == 401:
            self.s.telegram.set_runtime_status("invalid_token", "Telegram rejected the token.")
            self._close()  # stays idle until the owner saves a new token
        elif exc.code == 409:
            self.s.telegram.set_runtime_status(
                "conflict", "Another program is polling this bot (or a webhook is set)."
            )
            self._stop.wait(30)
            self._version = -1  # reconnect: deleteWebhook again
            self._close()
        else:
            self.s.telegram.set_runtime_status("unreachable", "Could not reach Telegram.")
            self._stop.wait(min(60, exc.retry_after or 10))

    def _close(self) -> None:
        if self._api is not None:
            self._api.close()
            self._api = None

    # --------------------------------------------------------------- actions

    def _perform(self, action: Action) -> None:
        api = self._api
        if api is None:
            return
        try:
            if action.kind == "answer" and action.callback_id:
                api.answer_callback(action.callback_id, action.text or None)
            elif action.kind == "leave":
                api.leave_chat(action.chat_id)
            elif action.kind == "send":
                self._pace()
                api.send_message(action.chat_id, action.text, buttons=action.buttons)
            elif action.kind == "edit" and action.message_id:
                api.edit_message(
                    action.chat_id, action.message_id, action.text, buttons=action.buttons
                )
        except TelegramError as exc:
            if exc.code == 429 and exc.retry_after:
                self._stop.wait(min(exc.retry_after, 60))
            log.warning("telegram.action_failed", kind=action.kind, code=exc.code)

    def flush_outbox(self, limit: int = 10) -> int:
        link = self.s.telegram.linked()
        if link is None or self._api is None:
            return 0
        sent = 0
        for note in self.s.notifications.pending(limit):
            if self._send_note(link.chat_id, note):
                sent += 1
            elif self._stop.is_set():
                break
        return sent

    def _send_note(self, chat_id: int, note: NotificationView) -> bool:
        api = self._api
        if api is None:
            return False
        p = note.payload
        try:
            self._pace()
            if note.kind == "document":
                path = material_path(self.s.settings.data_dir, str(p.get("path") or ""))
                if path is None:
                    self.s.notifications.mark_failed(note.id, "file missing", final=True)
                    return False
                api.send_document(
                    chat_id, str(p["filename"]), path.read_bytes(), str(p["mime"]),
                    str(p.get("caption") or ""),
                )  # fmt: skip
            elif note.kind == "job_alert":
                text, buttons = self.dispatcher.job_card(str(p["job_id"]))
                api.send_message(chat_id, "New match\n" + text, buttons=buttons)
            else:
                api.send_message(
                    chat_id, str(p.get("text") or ""), buttons=p.get("buttons"),
                    entities=p.get("entities"),
                )  # fmt: skip
        except TelegramError as exc:
            if exc.code == 429:
                self.s.notifications.defer(note.id, exc.retry_after or 5)
                self._stop.wait(min(exc.retry_after or 5, 60))
            elif exc.code == 403:  # the owner blocked the bot or deleted the chat
                self.s.telegram.set_delivery("unreachable")
                self.s.notifications.mark_failed(note.id, "blocked by the user", 300)
            else:
                self.s.notifications.mark_failed(note.id, exc.description, 30)
            return False
        except Exception as exc:  # e.g. the job was deleted: never retry forever
            self.s.notifications.mark_failed(note.id, redact(type(exc).__name__), 30)
            return False
        self.s.notifications.mark_sent(note.id)
        return True

    def _pace(self) -> None:
        wait = self._last_send + SEND_GAP_S - time.monotonic()
        if wait > 0:
            self._stop.wait(wait)
        self._last_send = time.monotonic()
