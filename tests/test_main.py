"""Tests for main.build_system + CLI paths (no servers/bot started, no network)."""
import logging
import os

from audio.router import LoggingRouter
from bot.telegram_bot import BotCore
from config import load_config
from main import build_system, main
from tts.engine import TTSEngine


def _write_cfg(tmp_path):
    p = tmp_path / "config.yaml"
    def path(name):
        return (tmp_path / name).as_posix()
    p.write_text(
        "paths:\n"
        f"  cache_dir: {path('cache')!r}\n"
        f"  logs_dir: {path('logs')!r}\n"
        f"  assets_dir: {path('assets')!r}\n"
        f"  chime_file: {path('assets/chime.wav')!r}\n"
        f"  db_file: {path('storage/a.db')!r}\n"
        f"  overrides_file: {path('storage/ov.json')!r}\n"
        f"  operators_store: {path('storage/op.json')!r}\n"
        f"  dictionaries_store: {path('storage/dic.json')!r}\n"
        "dashboard:\n  enabled: false\n",
        encoding="utf-8",
    )
    return str(p)


def _restore_logging():
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)


def test_build_system_wires_components(tmp_path):
    cfg = load_config(_write_cfg(tmp_path))
    ctx = build_system(cfg, dry_run=True)
    try:
        assert isinstance(ctx.core, BotCore)
        assert isinstance(ctx.tts, TTSEngine)
        assert isinstance(ctx.router, LoggingRouter)          # dry-run
        # ensure_chime ran during build.
        assert os.path.exists(cfg.get("paths.chime_file"))
        # Auth kill-switch is wired to the router's stop().
        ctx.auth.kill()
        assert ctx.router.stopped is True
    finally:
        pass


def test_cli_make_chime(tmp_path):
    cfg_path = _write_cfg(tmp_path)
    try:
        rc = main(["--make-chime", "--config", cfg_path])
        assert rc == 0
        assert os.path.exists((tmp_path / "assets" / "chime.wav"))
    finally:
        _restore_logging()


def test_cli_preview_malformed_returns_error_without_network(tmp_path):
    cfg_path = _write_cfg(tmp_path)
    try:
        # A malformed command fails at parse time — no TTS/network is touched.
        rc = main(["--preview", "totally invalid command", "--config", cfg_path])
        assert rc == 1
    finally:
        _restore_logging()
