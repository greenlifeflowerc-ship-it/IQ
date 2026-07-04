"""ElevenLabs TTS — primary Arabic engine (BUILD_SPEC §3/§8).

Implemented as a thin REST client over ``requests`` to avoid a heavy SDK
dependency and to keep 3.14 compatibility. The API key is OPERATOR-PROVIDED and
passed in by the orchestrator (from config secrets) — never hardcoded or logged.

Output is MP3. Errors are mapped onto the shared TTS exception hierarchy so the
orchestrator can fall back cleanly.
"""
from __future__ import annotations

import os

from tts.errors import TTSAuthError, TTSError, TTSNotConfigured, TTSQuotaError

_API_ROOT = "https://api.elevenlabs.io/v1/text-to-speech"
# 44.1 kHz / 128 kbps MP3 keeps quality consistent with the pipeline sample rate.
_OUTPUT_FORMAT = "mp3_44100_128"
_TIMEOUT = 30  # seconds


def synthesize(
    text: str,
    voice_id: str,
    out_path: str,
    *,
    api_key: str | None,
    model: str = "eleven_multilingual_v2",
) -> None:
    """Synthesize ``text`` with the given ElevenLabs ``voice_id`` to ``out_path``.

    Raises :class:`TTSNotConfigured` if key/voice are missing, :class:`TTSAuthError`
    on 401, :class:`TTSQuotaError` on 429, and :class:`TTSError` otherwise.
    """
    if not api_key:
        raise TTSNotConfigured("ElevenLabs API key not configured")
    if not voice_id:
        raise TTSNotConfigured("ElevenLabs voice_id not configured")
    if not text or not text.strip():
        raise TTSError("ElevenLabs: empty text")

    try:
        import requests
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise TTSError("the 'requests' package is required for ElevenLabs") from exc

    url = f"{_API_ROOT}/{voice_id}?output_format={_OUTPUT_FORMAT}"
    headers = {
        "xi-api-key": api_key,
        "accept": "audio/mpeg",
        "content-type": "application/json",
    }
    payload = {
        "text": text,
        "model_id": model,
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=_TIMEOUT)
    except Exception as exc:  # network/DNS/timeout
        raise TTSError(f"ElevenLabs request failed: {exc}") from exc

    if resp.status_code == 401:
        raise TTSAuthError("ElevenLabs authentication failed (401)")
    if resp.status_code == 429:
        raise TTSQuotaError("ElevenLabs quota exhausted or rate-limited (429)")
    if resp.status_code != 200:
        # Body may carry a JSON error detail; keep it short and key-free.
        detail = _short_detail(resp)
        raise TTSError(f"ElevenLabs error {resp.status_code}: {detail}")

    content = resp.content
    if not content:
        raise TTSError("ElevenLabs returned empty audio")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(content)
    os.replace(tmp, out_path)


def _short_detail(resp) -> str:
    try:
        data = resp.json()
        return str(data.get("detail", data))[:200]
    except Exception:
        return (resp.text or "")[:200]


__all__ = ["synthesize"]
