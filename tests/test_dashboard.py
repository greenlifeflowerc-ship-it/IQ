"""Tests for the FastAPI dashboard (dashboard.app) via Starlette TestClient."""
import base64
import os
import re
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from audio.router import LoggingRouter  # noqa: E402
from bot.auth import AuthManager  # noqa: E402
from bot.telegram_bot import BotCore  # noqa: E402
from config import load_config  # noqa: E402
from dashboard.app import create_app  # noqa: E402
from nlp.arabic_text import OverrideStore  # noqa: E402
from nlp.dictionaries.destinations import get_destination  # noqa: E402
from nlp.dictionaries.store import DictionaryStore  # noqa: E402
from storage.audit import AuditLog  # noqa: E402
from storage.db import Database  # noqa: E402

ACTOR = 100


class FakeTTS:
    def __init__(self, cache_dir):
        self.path = os.path.join(cache_dir, "fake.wav")
        sf.write(self.path, np.zeros(4410, dtype="float32"), 44100)

    def synthesize_announcement(self, text_ar, text_en, stale_fallback=False):
        return SimpleNamespace(path=self.path, cached=False, is_stale=False,
                               ar_engine="edge", en_engine="edge")


def _build(tmp_path, *, confirm=(), require_auth=False):
    cache = tmp_path / "cache"
    cache.mkdir()
    yaml = tmp_path / "config.yaml"
    yaml.write_text(
        "paths:\n"
        f"  cache_dir: {cache.as_posix()!r}\n"
        "dashboard:\n"
        f"  require_auth: {'true' if require_auth else 'false'}\n"
        "  operator_id: 100\n",
        encoding="utf-8",
    )
    cfg = load_config(path=str(yaml))
    auth = AuthManager(operators={ACTOR}, admins={ACTOR},
                       require_confirmation_for=confirm)
    audit = AuditLog(Database(str(tmp_path / "a.db")))
    router = LoggingRouter()
    overrides = OverrideStore(str(tmp_path / "ov.json"))
    dict_store = DictionaryStore(str(tmp_path / "dic.json"))
    tts = FakeTTS(cfg.get("paths.cache_dir"))
    core = BotCore(auth=auth, tts_engine=tts, audit=audit, router=router, overrides=overrides)
    app = create_app(core=core, auth=auth, audit=audit, tts_engine=tts, config=cfg,
                     overrides=overrides, dict_store=dict_store, actor_id=ACTOR)
    ctx = SimpleNamespace(auth=auth, audit=audit, router=router, overrides=overrides,
                          dict_store=dict_store, cfg=cfg)
    return TestClient(app), ctx


def test_home_and_health(tmp_path):
    client, _ = _build(tmp_path)
    r = client.get("/")
    assert r.status_code == 200 and "New announcement" in r.text
    h = client.get("/health")
    assert h.status_code == 200 and h.json()["status"] == "ok"


def test_preview_does_not_broadcast(tmp_path):
    client, ctx = _build(tmp_path)
    r = client.post("/preview", data={"command": "IA 215 IST G 24"})
    assert r.status_code == 200
    assert "مِئَتَان وَخَمْسَةَ عَشَرَ" in r.text          # Arabic 215 rendered
    assert "/audio?name=fake.wav" in r.text
    assert ctx.router.play_count == 0                      # not broadcast
    assert ctx.audit.counts()["total"] == 0               # nothing logged


def test_broadcast_plays_and_logs(tmp_path):
    client, ctx = _build(tmp_path)
    r = client.post("/broadcast", data={"command": "IA 215 IST G 24"})
    assert r.status_code == 200
    assert ctx.router.last_played is not None
    assert ctx.audit.counts()["success"] == 1


def test_audio_serving_and_traversal_guard(tmp_path):
    client, _ = _build(tmp_path)
    client.post("/broadcast", data={"command": "IA 215 IST G 24"})
    ok = client.get("/audio", params={"name": "fake.wav"})
    assert ok.status_code == 200 and ok.headers["content-type"].startswith("audio/")
    # Path traversal is neutralized to a basename → not found.
    bad = client.get("/audio", params={"name": "../../config.py"})
    assert bad.status_code == 404


def test_logs_and_csv_export(tmp_path):
    client, _ = _build(tmp_path)
    client.post("/broadcast", data={"command": "IA 215 IST G 24"})
    logs = client.get("/logs")
    assert logs.status_code == 200 and "IA 215 IST G 24" in logs.text
    csv = client.get("/logs/export.csv")
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert "text_ar" in csv.text


def test_manage_add_operator(tmp_path):
    client, ctx = _build(tmp_path)
    r = client.post("/manage/operator",
                    data={"action": "add", "user_id": "555", "role": "operator"})
    assert r.status_code == 200          # followed redirect to /manage
    assert 555 in ctx.auth.operators


def test_manage_add_destination_then_usable(tmp_path):
    client, ctx = _build(tmp_path)
    client.post("/manage/destination",
                data={"action": "add", "code": "MED", "ar": "الْمَدِينَة", "en": "Madinah"})
    assert get_destination("MED") is not None      # live dictionary updated
    # And a fresh store from the same file has it persisted.
    reloaded = DictionaryStore(str(tmp_path / "dic.json"))
    assert "MED" in reloaded.added()["destinations"]


def test_manage_add_override(tmp_path):
    client, ctx = _build(tmp_path)
    client.post("/manage/override",
                data={"action": "add", "text": "زوينة", "value": "زُوَيْنَة"})
    assert ctx.overrides.get("زوينة") == "زُوَيْنَة"


def test_confirmation_flow_via_web(tmp_path):
    client, ctx = _build(tmp_path, confirm={"final_call"})
    r = client.post("/broadcast", data={"command": "IA F 215 IST G 24"})
    assert "Confirmation required" in r.text
    token = re.search(r'name="token" value="([^"]+)"', r.text).group(1)
    done = client.post("/confirm", data={"token": token})
    assert done.status_code == 200
    assert ctx.audit.counts()["success"] == 1


def test_basic_auth_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "s3cret")
    client, _ = _build(tmp_path, require_auth=True)
    assert client.get("/").status_code == 401
    creds = base64.b64encode(b"admin:s3cret").decode()
    ok = client.get("/", headers={"Authorization": f"Basic {creds}"})
    assert ok.status_code == 200
