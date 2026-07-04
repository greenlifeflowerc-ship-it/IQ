"""TTS exception hierarchy (kept in its own module to avoid circular imports
between the orchestrator and the individual engine wrappers)."""
from __future__ import annotations


class TTSError(Exception):
    """Base class for any text-to-speech failure."""


class TTSNotConfigured(TTSError):
    """The engine cannot run because required config/secret is missing."""


class TTSAuthError(TTSError):
    """Authentication rejected (e.g. bad/expired API key)."""


class TTSQuotaError(TTSError):
    """Quota exhausted or rate-limited by the provider."""


class TTSAllFailed(TTSError):
    """Every engine in the fallback chain failed for a segment."""


__all__ = [
    "TTSError",
    "TTSNotConfigured",
    "TTSAuthError",
    "TTSQuotaError",
    "TTSAllFailed",
]
