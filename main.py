"""Entry point (BUILD_SPEC §4): starts the Telegram bot + dashboard + watchdog.

Usage:
    python main.py                     # run everything (needs config.yaml + .env)
    python main.py --dry-run           # log playback instead of using an audio device
    python main.py --no-bot            # dashboard + watchdog only
    python main.py --preview "IA 215 IST G 24"   # generate text+audio, print, exit
    python main.py --make-chime        # (re)generate assets/chime.wav and exit

Components are wired once in ``build_system``; ``Runner`` owns the process
lifecycle. ``build_runner`` is also used by the Windows service (ops/service.py).
"""
from __future__ import annotations

import argparse
import logging
import os
import threading
from dataclasses import dataclass

from audio.router import build_router
from bot.auth import AuthManager
from bot.telegram_bot import BotCore, build_application
from config import Config, load_config
from nlp.arabic_text import OverrideStore
from nlp.dictionaries.destinations import DESTINATIONS
from nlp.dictionaries.store import DictionaryStore
from ops.alerts import AlertManager
from ops.logging_setup import setup_logging
from ops.watchdog import (
    HealthCheck,
    Watchdog,
    disk_space_check,
    http_health_check,
)
from storage.audit import AuditLog
from storage.db import Database
from tts.engine import TTSEngine

log = logging.getLogger("main")

# Static Arabic fragments to pre-render at startup (intro + closing).
_STATIC_FRAGMENTS = ["اِنْتِبَاهْ، رَجَاءً", "شُكْرًا"]


@dataclass
class SystemContext:
    cfg: Config
    auth: AuthManager
    audit: AuditLog
    tts: TTSEngine
    router: object
    overrides: OverrideStore
    dict_store: DictionaryStore
    alerts: AlertManager
    core: BotCore
    cache_dir: str


def build_system(cfg: Config, *, dry_run: bool = False) -> SystemContext:
    """Wire all components together (no servers started, no logging configured)."""
    cache_dir = cfg.get("paths.cache_dir")

    dict_store = DictionaryStore(cfg.get("paths.dictionaries_store"))   # applies runtime additions
    overrides = OverrideStore(cfg.get("paths.overrides_file"))
    audit = AuditLog(Database(cfg.get("paths.db_file")))

    alerts = AlertManager(
        token=cfg.secret("TELEGRAM_BOT_TOKEN"),
        admin_chat_id=cfg.get("alerts.admin_chat_id"),
    )

    router = build_router(cfg, dry_run=dry_run)
    auth = AuthManager.from_config(cfg, on_kill=router.stop)

    tts = TTSEngine.from_config(cfg, alert_cb=alerts.alert)
    tts.ensure_chime()

    core = BotCore(
        auth=auth, tts_engine=tts, audit=audit, router=router,
        overrides=overrides, default_zones=cfg.get("audio.default_zones") or ["general"],
    )
    return SystemContext(cfg, auth, audit, tts, router, overrides, dict_store,
                         alerts, core, cache_dir)


class Runner:
    def __init__(self, ctx: SystemContext, *, run_bot: bool = True,
                 run_dashboard: bool = True, pregenerate: bool | None = None):
        self.ctx = ctx
        self.run_bot = run_bot
        self.run_dashboard = run_dashboard
        self.pregenerate = ctx.cfg.get("tts.pregenerate", True) if pregenerate is None else pregenerate
        self._stop_event = threading.Event()
        self._watchdog: Watchdog | None = None
        self._uvicorn = None
        self._ptb_app = None

    # -- lifecycle ---------------------------------------------------------
    def run(self) -> None:
        cfg = self.ctx.cfg
        for warning in cfg.validate():
            log.warning("CONFIG: %s", warning)

        if self.run_dashboard and cfg.get("dashboard.enabled"):
            self._start_dashboard()
        self._start_watchdog()
        if self.pregenerate:
            self._start_pregen()

        token = cfg.secret("TELEGRAM_BOT_TOKEN")
        if self.run_bot and token:
            self._run_bot(token)     # blocks (polling) in the main thread
        else:
            if self.run_bot and not token:
                log.warning("no TELEGRAM_BOT_TOKEN configured — Telegram bot disabled")
            log.info("running without the bot; press Ctrl+C to stop")
            try:
                self._stop_event.wait()
            except KeyboardInterrupt:
                pass
        self.shutdown()

    def _run_bot(self, token: str) -> None:
        download_dir = os.path.join(self.ctx.cache_dir, "voice")
        self._ptb_app = build_application(token, self.ctx.core, download_dir)
        log.info("starting Telegram bot (long polling)")
        try:
            self._ptb_app.run_polling()
        except (KeyboardInterrupt, SystemExit):
            pass

    def _start_dashboard(self) -> None:
        import uvicorn

        from dashboard.app import create_app

        cfg = self.ctx.cfg
        actor_id = cfg.get("dashboard.operator_id")
        if actor_id is None:
            actor_id = 0  # sentinel: unauthorized → preview/manage only (banner shown)
        elif not self.ctx.auth.is_authorized(actor_id):
            log.warning("dashboard.operator_id %s is not whitelisted — web broadcasting disabled", actor_id)

        app = create_app(
            core=self.ctx.core, auth=self.ctx.auth, audit=self.ctx.audit,
            tts_engine=self.ctx.tts, config=cfg, overrides=self.ctx.overrides,
            dict_store=self.ctx.dict_store, actor_id=actor_id,
        )
        host = cfg.get("dashboard.host", "127.0.0.1")
        port = cfg.get("dashboard.port", 8080)
        server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
        self._uvicorn = server
        threading.Thread(target=server.run, name="dashboard", daemon=True).start()
        log.info("dashboard on http://%s:%s", host, port)

    def _start_watchdog(self) -> None:
        cfg = self.ctx.cfg
        checks = [HealthCheck("disk", disk_space_check(self.ctx.cache_dir, min_mb=200))]
        if self.run_dashboard and cfg.get("dashboard.enabled"):
            host = cfg.get("dashboard.host", "127.0.0.1")
            port = cfg.get("dashboard.port", 8080)
            checks.append(HealthCheck(
                "dashboard", http_health_check(f"http://{host}:{port}/health")))
        self._watchdog = Watchdog(checks, alert_fn=self.ctx.alerts.alert, interval=30.0)
        self._watchdog.start()
        log.info("watchdog started (%d checks)", len(checks))

    def _start_pregen(self) -> None:
        def _run():
            fragments = list(_STATIC_FRAGMENTS) + [v["ar"] for v in DESTINATIONS.values()]
            log.info("pre-generating %d static fragments…", len(fragments))
            summary = self.ctx.tts.pregenerate(fragments, lang="ar")
            log.info("pre-generation done: %s", summary)
        threading.Thread(target=_run, name="pregen", daemon=True).start()

    def shutdown(self) -> None:
        log.info("shutting down…")
        self._stop_event.set()
        if self._watchdog:
            self._watchdog.stop()
        if self._uvicorn:
            self._uvicorn.should_exit = True


def build_runner(config_path: str | None = None, *, dry_run: bool = False,
                 run_bot: bool = True, run_dashboard: bool = True,
                 pregenerate: bool | None = None) -> Runner:
    cfg = load_config(config_path)
    setup_logging(cfg)
    ctx = build_system(cfg, dry_run=dry_run)
    return Runner(ctx, run_bot=run_bot, run_dashboard=run_dashboard, pregenerate=pregenerate)


# --- CLI -------------------------------------------------------------------

def _parse_args(argv=None):
    p = argparse.ArgumentParser(description="Airport voice-announcement system")
    p.add_argument("--config", default=None, help="path to config.yaml")
    p.add_argument("--dry-run", action="store_true", help="log playback instead of using an audio device")
    p.add_argument("--no-bot", action="store_true", help="do not start the Telegram bot")
    p.add_argument("--no-dashboard", action="store_true", help="do not start the dashboard")
    p.add_argument("--no-pregenerate", action="store_true", help="skip startup pre-generation")
    p.add_argument("--make-chime", action="store_true", help="(re)generate assets/chime.wav and exit")
    p.add_argument("--preview", metavar="CMD", help="generate text+audio for CMD, print, and exit")
    p.add_argument("--gui", action="store_true", help="open the desktop control panel (Tkinter)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv)

    if args.gui:
        import gui
        gui.main()
        return 0

    cfg = load_config(args.config)
    setup_logging(cfg)

    if args.make_chime:
        from tts import postprocess
        path = cfg.get("paths.chime_file")
        postprocess.make_chime(path, sample_rate=cfg.get("tts.sample_rate", 44100))
        print(f"chime written to {path}")
        return 0

    if args.preview:
        return _run_preview(cfg, args.preview)

    runner = build_runner(
        args.config, dry_run=args.dry_run,
        run_bot=not args.no_bot, run_dashboard=not args.no_dashboard,
        pregenerate=(False if args.no_pregenerate else None),
    )
    runner.run()
    return 0


def _run_preview(cfg: Config, command: str) -> int:
    ctx = build_system(cfg, dry_run=True)
    cli_actor = -1
    ctx.auth.operators.add(cli_actor)   # authorize the CLI actor for this run
    reply = ctx.core.preview(cli_actor, "cli", command)
    print("OK:" if reply.ok else "ERROR:", reply.text)
    if reply.text_ar:
        print("AR:", reply.text_ar)
    if reply.text_en:
        print("EN:", reply.text_en)
    if reply.audio_path:
        print("audio:", reply.audio_path)
    return 0 if reply.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
