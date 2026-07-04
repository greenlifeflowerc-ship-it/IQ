"""Tests for bot.telegram_bot.BotCore — the full command lifecycle with real
Auth + Audit + LoggingRouter, and a fake TTS engine (no network)."""
from types import SimpleNamespace

import pytest

from audio.router import LoggingRouter
from bot.auth import AuthManager
from bot.telegram_bot import BotCore
from storage.audit import AuditLog
from storage.db import Database
from tts.errors import TTSAllFailed


class FakeTTS:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def synthesize_announcement(self, text_ar, text_en, stale_fallback=False):
        self.calls += 1
        if self.fail:
            raise TTSAllFailed("boom")
        return SimpleNamespace(path="cache/fake.wav", cached=False, is_stale=False,
                               ar_engine="edge", en_engine="edge")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make_core(tmp_path, *, operators={1}, admins={2}, rate=6,
              confirm=(), tts_fail=False):
    auth = AuthManager(operators=operators, admins=admins, rate_limit_per_min=rate,
                       require_confirmation_for=confirm, clock=Clock())
    audit = AuditLog(Database(str(tmp_path / "a.db")))
    router = LoggingRouter()
    tts = FakeTTS(fail=tts_fail)
    core = BotCore(auth=auth, tts_engine=tts, audit=audit, router=router)
    return core, auth, audit, router, tts


def test_unauthorized_rejected_and_logged(tmp_path):
    core, _, audit, router, _ = make_core(tmp_path)
    r = core.handle_command(999, "intruder", "IA 215 IST G 24")
    assert r.ok is False
    assert router.play_count == 0
    rows = audit.recent()
    assert rows[0]["type"] == "unauthorized" and rows[0]["status"] == "failed"


def test_departure_success_broadcasts_and_logs(tmp_path):
    core, _, audit, router, tts = make_core(tmp_path)
    r = core.handle_command(1, "op", "IA 215 IST G 24")
    assert r.ok is True
    assert router.last_played is not None
    assert router.last_played[0] == "cache/fake.wav"
    assert "مِئَتَان وَخَمْسَةَ عَشَرَ" in r.text_ar   # 215 in Arabic words
    assert "215" in r.text_en and "Gate 24" in r.text_en
    row = audit.recent()[0]
    assert row["status"] == "success" and row["type"] == "departure"
    assert row["dest"] == "IST" and row["zones"] == "general"


def test_paging_resolves_name(tmp_path):
    core, *_ = make_core(tmp_path)
    r = core.handle_command(1, "op", "N محمد")
    assert r.ok and "مُحَمَّد" in r.text_ar


def test_malformed_not_broadcast(tmp_path):
    core, _, audit, router, _ = make_core(tmp_path)
    r = core.handle_command(1, "op", "IA nonsense")
    assert r.ok is False
    assert router.play_count == 0
    assert audit.recent()[0]["type"] == "malformed"


def test_kill_switch_blocks_then_resume(tmp_path):
    core, auth, _, router, _ = make_core(tmp_path)
    assert core.kill(2).ok is True            # admin kills
    assert auth.paused is True
    blocked = core.handle_command(1, "op", "IA 215 IST G 24")
    assert blocked.ok is False and router.play_count == 0
    assert core.resume(2).ok is True
    ok = core.handle_command(1, "op", "IA 215 IST G 24")
    assert ok.ok is True


def test_kill_requires_admin(tmp_path):
    core, *_ = make_core(tmp_path)
    assert core.kill(1).ok is False           # operator, not admin


def test_rate_limit_blocks_third(tmp_path):
    core, _, audit, router, _ = make_core(tmp_path, rate=2)
    assert core.handle_command(1, "op", "IA 215 IST G 24").ok is True
    assert core.handle_command(1, "op", "IA 216 IST G 24").ok is True
    third = core.handle_command(1, "op", "IA 217 IST G 24")
    assert third.ok is False
    assert any(r["error"] == "rate_limited" for r in audit.recent())


def test_confirmation_flow(tmp_path):
    core, *_ = make_core(tmp_path, confirm={"final_call"})
    staged = core.handle_command(1, "op", "IA F 215 IST G 24")
    assert staged.needs_confirmation and staged.confirm_token
    # Wrong user cannot confirm.
    assert core.confirm(999, staged.confirm_token).ok is False
    done = core.confirm(1, staged.confirm_token)
    assert done.ok is True and done.text_ar


def test_confirmation_invalid_token(tmp_path):
    core, *_ = make_core(tmp_path)
    assert core.confirm(1, "nope").ok is False


def test_voice_passthrough(tmp_path):
    core, _, audit, router, _ = make_core(tmp_path)
    r = core.handle_voice(1, "op", "cache/voice.ogg")
    assert r.ok is True
    assert router.last_played[0] == "cache/voice.ogg"
    assert audit.recent()[0]["type"] == "direct_voice"


def test_tts_failure_logs_and_reports(tmp_path):
    core, _, audit, router, _ = make_core(tmp_path, tts_fail=True)
    r = core.handle_command(1, "op", "IA 215 IST G 24")
    assert r.ok is False
    assert router.play_count == 0
    assert audit.recent()[0]["error"].startswith("tts:")


def test_preview_does_not_broadcast(tmp_path):
    core, _, audit, router, _ = make_core(tmp_path)
    r = core.preview(1, "op", "IA 215 IST G 24")
    assert r.ok is True and r.text_ar and r.text_en
    assert router.play_count == 0                 # nothing broadcast
    assert audit.counts()["total"] == 0           # nothing logged as a broadcast
