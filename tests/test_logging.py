"""Tests for ops.logging_setup — file creation, rotation config, Arabic safety."""
import logging
import os
from logging.handlers import RotatingFileHandler

from ops.logging_setup import setup_logging


def _teardown_root():
    root = logging.getLogger()
    for h in list(root.handlers):
        try:
            h.close()
        except Exception:
            pass
        root.removeHandler(h)


def test_setup_creates_logfile_and_handlers(tmp_path):
    try:
        setup_logging(logs_dir=str(tmp_path), max_bytes=1024, backups=3)
        root = logging.getLogger()
        assert any(isinstance(h, RotatingFileHandler) for h in root.handlers)
        assert os.path.exists(tmp_path / "app.log")
    finally:
        _teardown_root()


def test_arabic_logging_does_not_crash(tmp_path):
    try:
        setup_logging(logs_dir=str(tmp_path))
        logging.getLogger("t").info("إعلان: مِئَتَان وَخَمْسَةَ عَشَرَ — شُكْرًا")
        for h in logging.getLogger().handlers:
            h.flush()
        content = open(tmp_path / "app.log", encoding="utf-8").read()
        assert "مِئَتَان" in content     # Arabic written to the UTF-8 file intact
    finally:
        _teardown_root()


def test_rotation_settings_applied(tmp_path):
    try:
        setup_logging(logs_dir=str(tmp_path), max_bytes=2048, backups=7)
        fh = next(h for h in logging.getLogger().handlers
                  if isinstance(h, RotatingFileHandler))
        assert fh.maxBytes == 2048 and fh.backupCount == 7
    finally:
        _teardown_root()
