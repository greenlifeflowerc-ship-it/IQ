"""Configuration loader (BUILD_SPEC §3 "Config/secrets").

Loads ``config.yaml`` layered over built-in defaults, and reads *secrets* from
the environment (``.env`` via python-dotenv) with an optional Windows Credential
Manager fallback. Never hardcodes or logs secrets.

Usage::

    from config import load_config
    cfg = load_config()                 # reads ./config.yaml (or defaults)
    warnings = cfg.validate()           # creates dirs, returns human warnings
    token = cfg.secret("TELEGRAM_BOT_TOKEN")
    voice = cfg.get("tts.edge.arabic_voice")
"""
from __future__ import annotations

import copy
import os
from typing import Any

# --- Project root & path helpers -------------------------------------------

ROOT = os.path.dirname(os.path.abspath(__file__))


def _abs(path: str) -> str:
    """Resolve ``path`` against the project root unless already absolute."""
    if not path:
        return path
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(ROOT, path))


# --- Built-in defaults (documented in config.example.yaml) ------------------

DEFAULTS: dict[str, Any] = {
    "general": {
        "airport_name_ar": "مَطَارُ بَغْدَادَ الدُّوَلِيُّ",
        "airport_name_en": "Baghdad International Airport",
        "gap_ms": 500,          # silent gap between Arabic and English segments
        "language_order": ["ar", "en"],
    },
    "paths": {
        "cache_dir": "cache",
        "logs_dir": "logs",
        "assets_dir": "assets",
        "chime_file": "assets/chime.wav",
        "db_file": "storage/announcements.db",
        "overrides_file": "storage/overrides.json",
        "operators_store": "storage/operators.json",
        "dictionaries_store": "storage/dictionaries.json",
    },
    "tts": {
        "primary": "elevenlabs",       # elevenlabs | edge
        "fallback": "edge",            # edge | azure
        "sample_rate": 44100,
        "target_dbfs": -16.0,          # loudness-normalize target (dBFS)
        "pregenerate": True,           # pre-render static fragments at startup
        "elevenlabs": {
            "voice_id": "",            # OPERATOR-PROVIDED
            "model": "eleven_multilingual_v2",
        },
        "edge": {
            "arabic_voice": "ar-IQ-BasselNeural",
            "english_voice": "en-US-GuyNeural",
        },
    },
    "audio": {
        "output_device": None,         # name/index of the PA-feeding device; null = default
        "default_zones": ["general"],
        "zones": {
            "general": {"device": None, "relay": None},
        },
    },
    "telegram": {
        "admins": [],                  # OPERATOR-PROVIDED telegram user IDs
        "operators": [],               # OPERATOR-PROVIDED telegram user IDs
        "rate_limit_per_min": 6,
        "require_confirmation_for": ["final_call"],
        "enabled": True,
    },
    "dashboard": {
        "enabled": True,
        "host": "127.0.0.1",
        "port": 8080,
        "operator_id": None,     # whitelisted telegram id the web UI broadcasts *as*
        "require_auth": False,    # gate the UI behind HTTP Basic (uses DASHBOARD_PASSWORD)
        "auth_user": "admin",
    },
    "alerts": {
        "admin_chat_id": None,         # where the watchdog/alerts post failures
        "enabled": True,
    },
    "logging": {
        "level": "INFO",
        "rotate_max_bytes": 5 * 1024 * 1024,
        "rotate_backups": 5,
    },
}

# Paths in this section are resolved to absolute at load time.
_PATH_KEYS = (
    "cache_dir", "logs_dir", "assets_dir", "chime_file",
    "db_file", "overrides_file", "operators_store", "dictionaries_store",
)


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge ``override`` into a copy of ``base``."""
    out = copy.deepcopy(base)
    for key, val in (override or {}).items():
        if key in out and isinstance(out[key], dict) and isinstance(val, dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


class Config:
    """Dotted-key access over the merged config dict, plus secret resolution."""

    def __init__(self, data: dict[str, Any]):
        self._data = data

    # -- access ------------------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    def section(self, name: str) -> dict[str, Any]:
        val = self._data.get(name, {})
        return val if isinstance(val, dict) else {}

    @property
    def data(self) -> dict[str, Any]:
        return self._data

    # -- secrets -----------------------------------------------------------
    def secret(self, name: str, default: str | None = None) -> str | None:
        """Resolve a secret: environment variable first, then Windows Credential
        Manager (if ``keyring`` is available), else ``default``. Never logged."""
        val = os.environ.get(name)
        if val:
            return val
        try:  # optional dependency; wired fully in a later phase
            import keyring  # type: ignore

            stored = keyring.get_password("airport_announcer", name)
            if stored:
                return stored
        except Exception:
            pass
        return default

    # -- validation --------------------------------------------------------
    def validate(self) -> list[str]:
        """Create required directories and return a list of human-readable
        warnings (e.g. missing operator-provided secrets). Never raises for
        missing secrets — the app degrades gracefully and alerts instead."""
        warnings: list[str] = []

        for key in ("cache_dir", "logs_dir", "assets_dir"):
            d = self.get(f"paths.{key}")
            if d:
                os.makedirs(d, exist_ok=True)
        for key in ("db_file", "overrides_file"):
            f = self.get(f"paths.{key}")
            if f:
                os.makedirs(os.path.dirname(f), exist_ok=True)

        # Secret presence checks (warn only).
        if not self.secret("TELEGRAM_BOT_TOKEN"):
            warnings.append(
                "TELEGRAM_BOT_TOKEN is not set — the Telegram bot cannot start "
                "until you add it (.env or Windows Credential Manager)."
            )
        if self.get("tts.primary") == "elevenlabs" and not self.secret("ELEVENLABS_API_KEY"):
            warnings.append(
                "ELEVENLABS_API_KEY is not set — primary TTS (ElevenLabs) is "
                "unavailable; the system will use the edge-tts fallback."
            )
        if not self.get("telegram.operators") and not self.get("telegram.admins"):
            warnings.append(
                "No telegram operators/admins configured — every command will be "
                "rejected until you add authorized user IDs to config.yaml."
            )

        chime = self.get("paths.chime_file")
        if chime and not os.path.exists(chime):
            warnings.append(
                f"Chime file not found at {chime} — run `python -m tts.postprocess "
                "--make-chime` (or start the app once) to generate a default chime."
            )
        return warnings


def _load_yaml(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        import yaml  # PyYAML
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise RuntimeError("PyYAML is required to read config.yaml (pip install pyyaml)") from exc
    with open(path, "r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh) or {}
    if not isinstance(loaded, dict):
        raise ValueError(f"config file {path} must be a YAML mapping at the top level")
    return loaded


def _load_dotenv() -> None:
    """Best-effort load of a local .env into the environment (no override)."""
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(ROOT, ".env"), override=False)
    except Exception:
        pass


def load_config(path: str | None = None) -> Config:
    """Load config from ``path`` (default ``<root>/config.yaml``), layered over
    :data:`DEFAULTS`. Resolves path settings to absolute and loads ``.env``.
    """
    _load_dotenv()
    cfg_path = path or os.path.join(ROOT, "config.yaml")
    user = _load_yaml(cfg_path)
    merged = _deep_merge(DEFAULTS, user)

    # Resolve path keys to absolute against the project root.
    paths = merged.setdefault("paths", {})
    for key in _PATH_KEYS:
        if paths.get(key):
            paths[key] = _abs(paths[key])

    return Config(merged)


__all__ = ["Config", "load_config", "DEFAULTS", "ROOT"]
