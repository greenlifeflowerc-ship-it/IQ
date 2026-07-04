"""Watchdog (BUILD_SPEC §6): periodic health checks + auto-restart + alerts.

Runs a set of :class:`HealthCheck`s on an interval in a background thread. On a
failing check it alerts the admin and, if the check provides a ``restart``
callback, attempts recovery. Designed to be testable: ``run_once`` executes one
pass synchronously and the clock/sleep are injectable.

For process-level crash recovery, run the app under a supervisor (NSSM / Windows
service — see ``ops/service.py``); this watchdog handles in-process subsystem
health (dashboard reachable, disk space, engine/bot liveness).
"""
from __future__ import annotations

import logging
import shutil
import threading
import time
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger("ops.watchdog")

# A check returns either a bool, or a (bool, detail) tuple.
CheckResult = "bool | tuple[bool, str]"


@dataclass
class HealthCheck:
    name: str
    check: Callable[[], object]
    restart: Callable[[], None] | None = None


def _normalize(result) -> tuple[bool, str]:
    if isinstance(result, tuple):
        ok, detail = result
        return bool(ok), str(detail)
    return bool(result), ""


class Watchdog:
    def __init__(
        self,
        checks: list[HealthCheck],
        *,
        alert_fn: Callable[[str], None] | None = None,
        interval: float = 30.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ):
        self.checks = checks
        self.alert_fn = alert_fn
        self.interval = interval
        self._sleep = sleep_fn
        self._fail_counts: dict[str, int] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self) -> dict[str, tuple[bool, str]]:
        results: dict[str, tuple[bool, str]] = {}
        for hc in self.checks:
            try:
                ok, detail = _normalize(hc.check())
            except Exception as exc:  # a check that throws is itself a failure
                ok, detail = False, f"check raised: {exc}"
            results[hc.name] = (ok, detail)
            if ok:
                if self._fail_counts.get(hc.name):
                    log.info("health check %s recovered", hc.name)
                self._fail_counts[hc.name] = 0
                continue

            self._fail_counts[hc.name] = self._fail_counts.get(hc.name, 0) + 1
            count = self._fail_counts[hc.name]
            self._alert(f"health check '{hc.name}' failed (x{count}): {detail}")
            if hc.restart:
                try:
                    hc.restart()
                    self._alert(f"attempted restart of '{hc.name}'")
                except Exception as exc:
                    self._alert(f"restart of '{hc.name}' failed: {exc}")
        return results

    def _alert(self, message: str) -> None:
        log.warning(message)
        if self.alert_fn:
            try:
                self.alert_fn(message)
            except Exception:
                log.exception("watchdog alert failed")

    # -- threaded loop -----------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="watchdog", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                log.exception("watchdog pass failed")
            self._sleep(self.interval)

    def stop(self) -> None:
        self._stop.set()


# --- built-in check factories ----------------------------------------------

def disk_space_check(path: str, min_mb: int = 200) -> Callable[[], tuple[bool, str]]:
    def _check():
        try:
            free_mb = shutil.disk_usage(path).free / (1024 * 1024)
        except OSError as exc:
            return False, f"cannot stat {path}: {exc}"
        return free_mb >= min_mb, f"{free_mb:.0f} MB free (min {min_mb})"
    return _check


def http_health_check(url: str, timeout: float = 5.0) -> Callable[[], tuple[bool, str]]:
    def _check():
        try:
            import requests
            resp = requests.get(url, timeout=timeout)
            return resp.status_code == 200, f"HTTP {resp.status_code}"
        except Exception as exc:
            return False, str(exc)
    return _check


def liveness_check(is_alive: Callable[[], bool], label: str = "subsystem") -> Callable[[], tuple[bool, str]]:
    def _check():
        alive = bool(is_alive())
        return alive, f"{label} {'alive' if alive else 'not running'}"
    return _check


__all__ = [
    "HealthCheck", "Watchdog",
    "disk_space_check", "http_health_check", "liveness_check",
]
