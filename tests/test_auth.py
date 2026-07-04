"""Tests for bot.auth — roles, rate limiting, kill-switch, persistence."""
from bot.auth import ADMIN, OPERATOR, AuthManager


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


def test_roles_and_authorization():
    auth = AuthManager(operators={10}, admins={20})
    assert auth.role(10) == OPERATOR
    assert auth.role(20) == ADMIN
    assert auth.role(999) is None
    assert auth.is_authorized(10) and auth.is_authorized(20)
    assert not auth.is_authorized(999)
    assert auth.is_admin(20) and not auth.is_admin(10)


def test_admin_can_broadcast():
    auth = AuthManager(operators=set(), admins={20})
    assert auth.is_authorized(20)  # admins are implicitly authorized


def test_rate_limit_sliding_window():
    clk = Clock()
    auth = AuthManager(operators={1}, rate_limit_per_min=3, clock=clk)
    assert auth.check_rate_limit(1) is True
    assert auth.check_rate_limit(1) is True
    assert auth.check_rate_limit(1) is True
    assert auth.check_rate_limit(1) is False   # 4th within the minute
    clk.advance(61)
    assert auth.check_rate_limit(1) is True     # window reset


def test_rate_limit_is_per_user():
    clk = Clock()
    auth = AuthManager(operators={1, 2}, rate_limit_per_min=1, clock=clk)
    assert auth.check_rate_limit(1) is True
    assert auth.check_rate_limit(1) is False
    assert auth.check_rate_limit(2) is True     # different user unaffected


def test_kill_switch_and_callback():
    fired = []
    auth = AuthManager(admins={20}, on_kill=lambda: fired.append(True))
    assert auth.paused is False
    auth.kill()
    assert auth.paused is True and fired == [True]
    auth.resume()
    assert auth.paused is False


def test_confirmation_policy():
    auth = AuthManager(require_confirmation_for={"final_call"})
    assert auth.needs_confirmation("final_call") is True
    assert auth.needs_confirmation("departure") is False


def test_runtime_management_persists(tmp_path):
    store = str(tmp_path / "operators.json")
    auth = AuthManager(operators=set(), admins={1}, store_path=store)
    auth.add_operator(42)
    auth.add_admin(43)
    # A fresh manager loads the persisted store (overriding any seed).
    auth2 = AuthManager(operators=set(), admins=set(), store_path=store)
    assert 42 in auth2.operators
    assert 43 in auth2.admins
    auth2.remove_operator(42)
    auth3 = AuthManager(store_path=store)
    assert 42 not in auth3.operators
