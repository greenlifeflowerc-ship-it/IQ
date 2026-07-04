"""Tests for ops.alerts.AlertManager — delivery, throttling, resilience."""
from ops.alerts import AlertManager


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_alert_sends_and_logs():
    sent = []
    am = AlertManager(sender=sent.append, min_interval=60, clock=Clock())
    assert am.alert("tts down") is True
    assert sent == ["tts down"]


def test_identical_alert_is_throttled():
    sent = []
    clk = Clock()
    am = AlertManager(sender=sent.append, min_interval=60, clock=clk)
    assert am.alert("boom") is True
    assert am.alert("boom") is False        # within window → throttled
    assert sent == ["boom"]
    clk.t = 61
    assert am.alert("boom") is True         # window elapsed → sent again
    assert sent == ["boom", "boom"]


def test_distinct_alerts_not_throttled_together():
    sent = []
    am = AlertManager(sender=sent.append, min_interval=60, clock=Clock())
    am.alert("a")
    am.alert("b")
    assert sent == ["a", "b"]


def test_no_channel_configured_does_not_raise():
    # No sender injected and no token/chat → default sender no-ops, still returns True.
    am = AlertManager(min_interval=0)
    assert am.alert("no channel") is True


def test_sender_exception_is_swallowed():
    def boom(_msg):
        raise RuntimeError("network down")
    am = AlertManager(sender=boom, min_interval=0)
    # Must not propagate — alerting can never break the pipeline.
    assert am.alert("x") is True
