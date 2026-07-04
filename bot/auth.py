"""Access control (BUILD_SPEC §10): whitelist, roles, rate limiting, kill-switch,
and confirmation policy.

* Roles — ``operator`` (broadcast) and ``admin`` (broadcast + manage + kill-switch).
  Admins are implicitly authorized to broadcast.
* Rate limiting — a per-user sliding 60s window; the ``clock`` is injectable for
  deterministic tests.
* Kill-switch — an admin toggle that pauses all broadcasting and (via ``on_kill``)
  immediately stops any current playback.
* Runtime management — operator/admin changes persist to an optional JSON store so
  they survive restarts and override the config seed.
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Callable

OPERATOR = "operator"
ADMIN = "admin"

_WINDOW_SECONDS = 60.0


class AuthManager:
    def __init__(
        self,
        operators: object = (),
        admins: object = (),
        *,
        rate_limit_per_min: int = 6,
        require_confirmation_for: object = (),
        store_path: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        on_kill: Callable[[], None] | None = None,
    ):
        self.operators: set[int] = {int(x) for x in operators}
        self.admins: set[int] = {int(x) for x in admins}
        self.rate_limit_per_min = int(rate_limit_per_min)
        self.require_confirmation_for: set[str] = set(require_confirmation_for)
        self.store_path = store_path
        self._clock = clock
        self._on_kill = on_kill
        self._events: dict[int, list[float]] = {}
        self._paused = False
        self._lock = threading.RLock()
        if store_path and os.path.exists(store_path):
            self._load()

    # -- construction ------------------------------------------------------
    @classmethod
    def from_config(cls, cfg, *, on_kill=None, clock=time.monotonic) -> "AuthManager":
        return cls(
            operators=cfg.get("telegram.operators", []) or [],
            admins=cfg.get("telegram.admins", []) or [],
            rate_limit_per_min=cfg.get("telegram.rate_limit_per_min", 6),
            require_confirmation_for=cfg.get("telegram.require_confirmation_for", []) or [],
            store_path=cfg.get("paths.operators_store"),
            on_kill=on_kill,
            clock=clock,
        )

    # -- roles / authorization --------------------------------------------
    def role(self, user_id: int) -> str | None:
        if user_id in self.admins:
            return ADMIN
        if user_id in self.operators:
            return OPERATOR
        return None

    def is_authorized(self, user_id: int) -> bool:
        return user_id in self.operators or user_id in self.admins

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admins

    # -- rate limiting -----------------------------------------------------
    def check_rate_limit(self, user_id: int) -> bool:
        """Return True if the user may broadcast now (and record the event);
        False if they have hit the per-minute limit."""
        with self._lock:
            now = self._clock()
            window = self._events.setdefault(user_id, [])
            # Drop timestamps older than the window.
            cutoff = now - _WINDOW_SECONDS
            window[:] = [t for t in window if t >= cutoff]
            if len(window) >= self.rate_limit_per_min:
                return False
            window.append(now)
            return True

    # -- kill-switch -------------------------------------------------------
    @property
    def paused(self) -> bool:
        return self._paused

    def kill(self) -> None:
        with self._lock:
            self._paused = True
        if self._on_kill:
            try:
                self._on_kill()
            except Exception:
                pass

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    # -- confirmation policy ----------------------------------------------
    def needs_confirmation(self, ann_type: str) -> bool:
        return ann_type in self.require_confirmation_for

    # -- runtime management (dashboard/admin) ------------------------------
    def add_operator(self, user_id: int) -> None:
        with self._lock:
            self.operators.add(int(user_id))
            self._save()

    def remove_operator(self, user_id: int) -> None:
        with self._lock:
            self.operators.discard(int(user_id))
            self._save()

    def add_admin(self, user_id: int) -> None:
        with self._lock:
            self.admins.add(int(user_id))
            self._save()

    def remove_admin(self, user_id: int) -> None:
        with self._lock:
            self.admins.discard(int(user_id))
            self._save()

    # -- persistence -------------------------------------------------------
    def _load(self) -> None:
        try:
            with open(self.store_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self.operators = {int(x) for x in data.get("operators", [])}
            self.admins = {int(x) for x in data.get("admins", [])}
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    def _save(self) -> None:
        if not self.store_path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.store_path)), exist_ok=True)
        tmp = self.store_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(
                {"operators": sorted(self.operators), "admins": sorted(self.admins)},
                fh, ensure_ascii=False, indent=2,
            )
        os.replace(tmp, self.store_path)


__all__ = ["AuthManager", "OPERATOR", "ADMIN"]
