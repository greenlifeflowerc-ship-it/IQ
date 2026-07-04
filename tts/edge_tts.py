"""edge-tts wrapper — free Microsoft Edge neural voices (BUILD_SPEC §3/§8).

Used as the Arabic *fallback* and the English *primary* engine. edge-tts is an
async library; :func:`synthesize_sync` provides a blocking wrapper suitable for
running inside a worker thread (the bot offloads TTS via ``asyncio.to_thread``).

Requires network access (like all cloud TTS). Output is MP3.
"""
from __future__ import annotations

import asyncio
import os

from tts.errors import TTSError

# Import the third-party package under an alias so it is never confused with this
# same-named module (this module is ``tts.edge_tts``; the package is ``edge_tts``).
try:
    import edge_tts as _edge  # type: ignore
    _IMPORT_ERROR: Exception | None = None
except Exception as exc:  # pragma: no cover - dependency guard
    _edge = None
    _IMPORT_ERROR = exc


async def synthesize_async(text: str, voice: str, out_path: str) -> None:
    """Synthesize ``text`` with ``voice`` to ``out_path`` (MP3)."""
    if _edge is None:
        raise TTSError(f"edge-tts is not installed: {_IMPORT_ERROR}")
    if not text or not text.strip():
        raise TTSError("edge-tts: empty text")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".part"
    try:
        communicate = _edge.Communicate(text, voice)
        await communicate.save(tmp)
    except Exception as exc:  # network / voice / service errors
        _safe_remove(tmp)
        raise TTSError(f"edge-tts failed for voice {voice!r}: {exc}") from exc
    if not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
        _safe_remove(tmp)
        raise TTSError(f"edge-tts produced no audio for voice {voice!r}")
    os.replace(tmp, out_path)


def synthesize_sync(text: str, voice: str, out_path: str) -> None:
    """Blocking wrapper around :func:`synthesize_async`.

    Must NOT be called from within a running event loop — call it from a worker
    thread (``asyncio.to_thread``) when used from async code.
    """
    try:
        asyncio.run(synthesize_async(text, voice, out_path))
    except RuntimeError as exc:
        # e.g. "asyncio.run() cannot be called from a running event loop"
        raise TTSError(f"edge-tts sync wrapper misuse: {exc}") from exc


def list_default_voices() -> dict[str, str]:
    """Documented default voices for reference/tests."""
    return {
        "ar-IQ": "ar-IQ-BasselNeural",
        "ar-SA": "ar-SA-HamedNeural",
        "en-US": "en-US-GuyNeural",
        "en-GB": "en-GB-RyanNeural",
    }


def _safe_remove(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


__all__ = ["synthesize_async", "synthesize_sync", "list_default_voices"]
