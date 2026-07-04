"""Tests for config loading and dictionary integrity."""
import os

from config import load_config
from nlp.dictionaries.airlines import AIRLINES, get_airline
from nlp.dictionaries.destinations import DESTINATIONS, get_destination
from nlp.dictionaries.names import NAMES


# --- config ----------------------------------------------------------------

def test_config_defaults_and_dotted_access():
    cfg = load_config(path="does-not-exist.yaml")  # falls back to DEFAULTS
    assert cfg.get("general.airport_name_en") == "Baghdad International Airport"
    assert cfg.get("tts.edge.arabic_voice") == "ar-IQ-BasselNeural"
    assert cfg.get("nonexistent.key", "fallback") == "fallback"
    assert cfg.get("telegram.rate_limit_per_min") == 6


def test_config_secret_absent_returns_default(monkeypatch):
    # Hermetic: don't let a real local .env repopulate the secret.
    monkeypatch.setattr("config._load_dotenv", lambda: None)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    cfg = load_config(path="does-not-exist.yaml")
    assert cfg.secret("TELEGRAM_BOT_TOKEN") is None
    assert cfg.secret("TELEGRAM_BOT_TOKEN", "x") == "x"


def test_config_user_override_merges(tmp_path):
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(
        "dashboard:\n  port: 9999\ntelegram:\n  rate_limit_per_min: 3\n",
        encoding="utf-8",
    )
    cfg = load_config(path=str(yaml_path))
    assert cfg.get("dashboard.port") == 9999                 # overridden
    assert cfg.get("dashboard.host") == "127.0.0.1"          # default preserved
    assert cfg.get("telegram.rate_limit_per_min") == 3       # overridden


def test_config_validate_creates_dirs(tmp_path, monkeypatch):
    yaml_path = tmp_path / "config.yaml"
    cache = tmp_path / "c"
    logs = tmp_path / "l"
    assets = tmp_path / "a"
    db = tmp_path / "db" / "x.db"
    ov = tmp_path / "ov" / "o.json"
    yaml_path.write_text(
        "paths:\n"
        f"  cache_dir: {cache.as_posix()!r}\n"
        f"  logs_dir: {logs.as_posix()!r}\n"
        f"  assets_dir: {assets.as_posix()!r}\n"
        f"  db_file: {db.as_posix()!r}\n"
        f"  overrides_file: {ov.as_posix()!r}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("config._load_dotenv", lambda: None)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    cfg = load_config(path=str(yaml_path))
    warnings = cfg.validate()
    assert cache.is_dir() and logs.is_dir() and assets.is_dir()
    assert (tmp_path / "db").is_dir() and (tmp_path / "ov").is_dir()
    # No token configured → a warning is surfaced (not an exception).
    assert any("TELEGRAM_BOT_TOKEN" in w for w in warnings)


# --- dictionaries ----------------------------------------------------------

def test_destinations_seeded_and_lookup():
    assert len(DESTINATIONS) >= 36
    assert get_destination("ist")["en"] == "Istanbul"      # case-insensitive
    assert get_destination(" DXB ")["en"] == "Dubai"       # trimmed
    assert get_destination("ZZZ") is None
    # Every entry has both languages, non-empty.
    for code, val in DESTINATIONS.items():
        assert val.get("ar") and val.get("en"), code


def test_airlines_seeded():
    assert get_airline("ia")["en"] == "Iraqi Airways"
    assert "IA" in AIRLINES
    assert get_airline("XX") is None


def test_names_seeded_count_and_tashkeel():
    assert len(NAMES) >= 100
    # Values must carry at least one diacritic mark (tashkeel present).
    marks = {chr(c) for c in range(0x064B, 0x0653)} | {chr(0x0670)}
    diacritized = [v for v in NAMES.values() if any(ch in marks for ch in v)]
    assert len(diacritized) >= 100
