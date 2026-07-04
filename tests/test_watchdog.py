"""Tests for ops.watchdog — health checks, alerts, restart, built-in checks."""
from ops.watchdog import (
    HealthCheck,
    Watchdog,
    disk_space_check,
    http_health_check,
    liveness_check,
)


def test_passing_check_no_alert():
    alerts = []
    wd = Watchdog([HealthCheck("ok", lambda: True)], alert_fn=alerts.append)
    results = wd.run_once()
    assert results["ok"][0] is True
    assert alerts == []


def test_failing_check_alerts_and_counts():
    alerts = []
    wd = Watchdog([HealthCheck("db", lambda: (False, "no connection"))], alert_fn=alerts.append)
    wd.run_once()
    wd.run_once()
    assert wd._fail_counts["db"] == 2
    assert any("db" in a and "no connection" in a for a in alerts)


def test_restart_invoked_on_failure():
    restarted = []
    alerts = []
    hc = HealthCheck("svc", lambda: False, restart=lambda: restarted.append(True))
    Watchdog([hc], alert_fn=alerts.append).run_once()
    assert restarted == [True]
    assert any("restart" in a for a in alerts)


def test_check_that_raises_is_a_failure():
    def boom():
        raise ValueError("kaboom")
    alerts = []
    wd = Watchdog([HealthCheck("x", boom)], alert_fn=alerts.append)
    results = wd.run_once()
    assert results["x"][0] is False
    assert any("kaboom" in a for a in alerts)


def test_recovery_resets_count():
    state = {"ok": False}
    wd = Watchdog([HealthCheck("flap", lambda: state["ok"])], alert_fn=lambda m: None)
    wd.run_once()
    assert wd._fail_counts["flap"] == 1
    state["ok"] = True
    wd.run_once()
    assert wd._fail_counts["flap"] == 0


def test_disk_space_check(tmp_path):
    ok, detail = disk_space_check(str(tmp_path), min_mb=1)()
    assert ok is True and "free" in detail


def test_disk_space_check_fails_when_threshold_huge(tmp_path):
    ok, _ = disk_space_check(str(tmp_path), min_mb=10 ** 12)()   # 1 EB — never satisfied
    assert ok is False


def test_liveness_check():
    ok, _ = liveness_check(lambda: True, "bot")()
    assert ok is True
    down, detail = liveness_check(lambda: False, "bot")()
    assert down is False and "not running" in detail


def test_http_health_check_refused_port():
    ok, _ = http_health_check("http://127.0.0.1:9/health", timeout=1.0)()
    assert ok is False    # nothing listening → connection refused
