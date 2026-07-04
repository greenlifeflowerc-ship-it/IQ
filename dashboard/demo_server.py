"""Standalone demo launcher for the dashboard (visual check / local preview).

Wires real components with the free edge-tts engine and a dry-run LoggingRouter
(no PA hardware needed), seeds a little sample data, and serves the FastAPI app.
Run:  python -m dashboard.demo_server   (then open http://127.0.0.1:8080)

This is a convenience/preview entry point; production startup is main.py (Phase 6/7).
"""
import os

import uvicorn

from audio.router import LoggingRouter
from bot.auth import AuthManager
from bot.telegram_bot import BotCore
from config import ROOT, load_config
from dashboard.app import create_app
from nlp.arabic_text import OverrideStore
from nlp.dictionaries.store import DictionaryStore
from storage.audit import FAILED, SUCCESS, AuditLog, AuditRecord
from storage.db import Database
from tts.engine import TTSEngine

ACTOR_ID = 1


def build():
    cfg = load_config()
    cfg.validate()

    demo = os.path.join(ROOT, "cache", "_demo")
    os.makedirs(demo, exist_ok=True)

    auth = AuthManager(operators={ACTOR_ID}, admins={ACTOR_ID},
                       require_confirmation_for={"final_call"})
    audit = AuditLog(Database(os.path.join(demo, "demo.db")))
    router = LoggingRouter()
    overrides = OverrideStore(os.path.join(demo, "overrides.json"))
    dict_store = DictionaryStore(os.path.join(demo, "dictionaries.json"))
    tts = TTSEngine.from_config(cfg)

    _seed(audit, overrides, dict_store)

    core = BotCore(auth=auth, tts_engine=tts, audit=audit, router=router, overrides=overrides)
    return create_app(core=core, auth=auth, audit=audit, tts_engine=tts, config=cfg,
                      overrides=overrides, dict_store=dict_store, actor_id=ACTOR_ID)


def _seed(audit, overrides, dict_store):
    if audit.counts()["total"] == 0:
        audit.record_success(operator_id=1, operator_name="demo-op",
                             command_raw="IA 215 IST G 24", type="departure",
                             airline="IA", flight="215", dest="IST", gate="24",
                             text_ar="اِنْتِبَاهْ، رَجَاءً …", text_en="Attention please …",
                             audio_path="cache/ann_demo.wav", zones="general")
        audit.record_failure(error="unauthorized", operator_id=987654,
                             operator_name="stranger", command_raw="IA 9 DXB G 3",
                             type="unauthorized")
    if not overrides.all():
        overrides.set("زوينة", "زُوَيْنَة")
    if not dict_store.added()["destinations"]:
        dict_store.add_destination("MED", "الْمَدِينَة الْمُنَوَّرَة", "Madinah")


app = build()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
