"""Admin alerting (BUILD_SPEC §8/§6): notify the admin when something fails.

Wired into the TTS engine's ``alert_cb`` and the watchdog. Sends to Telegram via
a direct HTTPS call (thread-safe, works from the TTS worker threads without
touching any event loop) and always logs. Identical alerts are throttled so a
sustained outage doesn't spam the admin.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger("ops.alerts")


class AlertManager:
    def __init__(
        self,
        *,
        token: str | None = None,
        admin_chat_id: object = None,
        min_interval: float = 60.0,
        sender: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.token = token
        self.admin_chat_id = admin_chat_id
        self.min_interval = min_interval
        self._sender = sender
        self._clock = clock
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def alert(self, message: str) -> bool:
        """Log the alert and (throttled) notify the admin. Returns True if a
        notification was actually sent this call, False if throttled."""
        log.error("ALERT: %s", message)
        now = self._clock()
        with self._lock:
            last = self._last.get(message)
            if last is not None and (now - last) < self.min_interval:
                return False
            self._last[message] = now
        self._send(message)
        return True

    # -- delivery ----------------------------------------------------------
    def _send(self, message: str) -> None:
        sender = self._sender or self._telegram_sender
        try:
            sender(message)
        except Exception:
            log.exception("failed to deliver alert")

    def _telegram_sender(self, message: str) -> None:
        if not (self.token and self.admin_chat_id):
            return  # no channel configured — logging already happened
        import requests

        requests.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json={"chat_id": self.admin_chat_id, "text": f"⚠️ Airport PA: {message}"},
            timeout=10,
        )


__all__ = ["AlertManager"]
