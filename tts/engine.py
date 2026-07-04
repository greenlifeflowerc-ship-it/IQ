"""TTS orchestrator (BUILD_SPEC §8).

Responsibilities:
  * Arabic: try the primary engine (ElevenLabs) → fall back (edge-tts) on any
    error/quota exhaustion. English: always edge-tts.
  * Caching: per-segment and per-final-announcement, keyed by a hash of
    ``text + engine + voice`` (+ post-processing params for the final file). A
    cache hit spends no API quota and works offline.
  * Pre-generation: warm the cache for static fragments at startup.
  * Post-processing: normalize + chime + concat via ``tts.postprocess``.
  * Safety: if all engines fail and no cached audio exists for *this exact*
    announcement, the orchestrator fires an alert and raises — it will not
    broadcast unrelated stale audio on the PA. (Opt-in ``stale_fallback`` exists
    for callers that explicitly accept that risk.)

Engine methods are blocking (they call ffmpeg and the network). Async callers
must offload via ``asyncio.to_thread``.
"""
from __future__ import annotations

import hashlib
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from tts import edge_tts as edge_engine
from tts import elevenlabs_tts as el_engine
from tts import postprocess
from tts.errors import TTSAllFailed, TTSError

log = logging.getLogger("tts.engine")

AlertFn = Callable[[str], None]


@dataclass
class SegmentResult:
    path: str
    engine: str
    voice: str
    cached: bool


@dataclass
class AnnouncementAudio:
    path: str
    cached: bool          # final file served straight from cache
    is_stale: bool        # True only if a stale_fallback file was used
    ar_engine: str
    ar_voice: str
    en_engine: str
    en_voice: str


class TTSEngine:
    def __init__(
        self,
        *,
        cache_dir: str,
        chime_path: str,
        primary: str = "elevenlabs",
        fallback: str = "edge",
        elevenlabs_key: str | None = None,
        elevenlabs_voice: str = "",
        elevenlabs_model: str = "eleven_multilingual_v2",
        edge_arabic_voice: str = "ar-IQ-BasselNeural",
        edge_english_voice: str = "en-US-GuyNeural",
        gap_ms: int = 500,
        target_dbfs: float = -16.0,
        sample_rate: int = 44100,
        out_format: str = "wav",
        alert_cb: AlertFn | None = None,
    ):
        self.cache_dir = cache_dir
        self.chime_path = chime_path
        self.primary = primary
        self.fallback = fallback
        self.elevenlabs_key = elevenlabs_key
        self.elevenlabs_voice = elevenlabs_voice
        self.elevenlabs_model = elevenlabs_model
        self.edge_arabic_voice = edge_arabic_voice
        self.edge_english_voice = edge_english_voice
        self.gap_ms = gap_ms
        self.target_dbfs = target_dbfs
        self.sample_rate = sample_rate
        self.out_format = out_format
        self.alert_cb = alert_cb
        self.last_good_path: str | None = None
        os.makedirs(self.cache_dir, exist_ok=True)

    # -- construction ------------------------------------------------------
    @classmethod
    def from_config(cls, cfg, alert_cb: AlertFn | None = None) -> "TTSEngine":
        return cls(
            cache_dir=cfg.get("paths.cache_dir"),
            chime_path=cfg.get("paths.chime_file"),
            primary=cfg.get("tts.primary", "elevenlabs"),
            fallback=cfg.get("tts.fallback", "edge"),
            elevenlabs_key=cfg.secret("ELEVENLABS_API_KEY"),
            elevenlabs_voice=cfg.get("tts.elevenlabs.voice_id", ""),
            elevenlabs_model=cfg.get("tts.elevenlabs.model", "eleven_multilingual_v2"),
            edge_arabic_voice=cfg.get("tts.edge.arabic_voice", "ar-IQ-BasselNeural"),
            edge_english_voice=cfg.get("tts.edge.english_voice", "en-US-GuyNeural"),
            gap_ms=cfg.get("general.gap_ms", 500),
            target_dbfs=cfg.get("tts.target_dbfs", -16.0),
            sample_rate=cfg.get("tts.sample_rate", 44100),
            alert_cb=alert_cb,
        )

    # -- engine selection --------------------------------------------------
    def _arabic_order(self) -> list[tuple[str, str]]:
        """Ordered (engine, voice) candidates for Arabic."""
        order: list[tuple[str, str]] = []
        # Primary first (skip ElevenLabs if it is unusable — no key/voice).
        if self.primary == "elevenlabs" and self.elevenlabs_key and self.elevenlabs_voice:
            order.append(("elevenlabs", self.elevenlabs_voice))
        elif self.primary == "edge":
            order.append(("edge", self.edge_arabic_voice))
        # Fallback (edge is the supported fallback; azure is documented but stubbed).
        if self.fallback == "edge":
            order.append(("edge", self.edge_arabic_voice))
        # De-duplicate while preserving order.
        seen: set[tuple[str, str]] = set()
        deduped = []
        for item in order:
            if item not in seen:
                seen.add(item)
                deduped.append(item)
        if not deduped:
            deduped.append(("edge", self.edge_arabic_voice))
        return deduped

    def _english_order(self) -> list[tuple[str, str]]:
        # English is always edge-tts per spec.
        return [("edge", self.edge_english_voice)]

    # -- cache paths -------------------------------------------------------
    @staticmethod
    def _hash(*parts: str) -> str:
        h = hashlib.sha256("".join(parts).encode("utf-8")).hexdigest()
        return h[:20]

    def _segment_path(self, text: str, engine: str, voice: str) -> str:
        key = self._hash(text, engine, voice)
        return os.path.join(self.cache_dir, f"seg_{key}.mp3")

    def _final_path(self, ar_key: str, en_key: str) -> str:
        chime_sig = str(os.path.getsize(self.chime_path)) if (
            self.chime_path and os.path.exists(self.chime_path)) else "0"
        key = self._hash(
            ar_key, en_key, chime_sig,
            str(self.gap_ms), str(self.target_dbfs), str(self.sample_rate),
        )
        return os.path.join(self.cache_dir, f"ann_{key}.{self.out_format}")

    # -- low-level dispatch ------------------------------------------------
    def _run_engine(self, engine: str, text: str, voice: str, out_path: str) -> None:
        if engine == "elevenlabs":
            el_engine.synthesize(
                text, voice, out_path,
                api_key=self.elevenlabs_key, model=self.elevenlabs_model,
            )
        elif engine == "edge":
            edge_engine.synthesize_sync(text, voice, out_path)
        else:
            raise TTSError(f"unknown engine {engine!r}")

    def _synthesize_segment(self, text: str, order: list[tuple[str, str]]) -> SegmentResult:
        last_err: Exception | None = None
        for engine, voice in order:
            path = self._segment_path(text, engine, voice)
            if os.path.exists(path) and os.path.getsize(path) > 0:
                return SegmentResult(path=path, engine=engine, voice=voice, cached=True)
            try:
                self._run_engine(engine, text, voice, path)
                return SegmentResult(path=path, engine=engine, voice=voice, cached=False)
            except TTSError as exc:
                last_err = exc
                log.warning("TTS engine %s failed (voice %s): %s", engine, voice, exc)
                continue
        raise TTSAllFailed(
            f"all TTS engines failed for a segment: {last_err}"
        ) from last_err

    # -- public API --------------------------------------------------------
    def synthesize_arabic(self, text: str) -> SegmentResult:
        return self._synthesize_segment(text, self._arabic_order())

    def synthesize_english(self, text: str) -> SegmentResult:
        return self._synthesize_segment(text, self._english_order())

    def ensure_chime(self) -> str:
        """Generate the default chime if it does not exist. Returns its path."""
        if self.chime_path and not os.path.exists(self.chime_path):
            postprocess.make_chime(self.chime_path, sample_rate=self.sample_rate)
            log.info("generated default chime at %s", self.chime_path)
        return self.chime_path

    def synthesize_announcement(
        self,
        text_ar: str,
        text_en: str,
        *,
        stale_fallback: bool = False,
    ) -> AnnouncementAudio:
        """Produce the final ``chime → AR → gap → EN`` file for an announcement.

        Fast path: if the final file for the *preferred* engines already exists,
        return it without touching the network. Otherwise synthesize each segment
        (with fallback), post-process, and cache the result.
        """
        self.ensure_chime()

        # Fast path — preferred-engine final cache hit.
        pref_ar_engine, pref_ar_voice = self._arabic_order()[0]
        pref_en_engine, pref_en_voice = self._english_order()[0]
        pref_ar_key = self._hash(text_ar, pref_ar_engine, pref_ar_voice)
        pref_en_key = self._hash(text_en, pref_en_engine, pref_en_voice)
        pref_final = self._final_path(pref_ar_key, pref_en_key)
        if os.path.exists(pref_final) and os.path.getsize(pref_final) > 0:
            self.last_good_path = pref_final
            return AnnouncementAudio(
                path=pref_final, cached=True, is_stale=False,
                ar_engine=pref_ar_engine, ar_voice=pref_ar_voice,
                en_engine=pref_en_engine, en_voice=pref_en_voice,
            )

        # Synthesize AR + EN concurrently (they are independent network calls) so
        # latency ≈ the slower single segment instead of the sum of both.
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                fut_ar = pool.submit(self.synthesize_arabic, text_ar)
                fut_en = pool.submit(self.synthesize_english, text_en)
                ar_seg = fut_ar.result()
                en_seg = fut_en.result()
        except TTSError as exc:
            return self._handle_total_failure(text_ar, text_en, exc, stale_fallback)

        ar_key = self._hash(text_ar, ar_seg.engine, ar_seg.voice)
        en_key = self._hash(text_en, en_seg.engine, en_seg.voice)
        final_path = self._final_path(ar_key, en_key)

        if not (os.path.exists(final_path) and os.path.getsize(final_path) > 0):
            try:
                postprocess.build_announcement_audio(
                    chime_path=self.chime_path,
                    ar_path=ar_seg.path,
                    en_path=en_seg.path,
                    out_path=final_path,
                    gap_ms=self.gap_ms,
                    target_dbfs=self.target_dbfs,
                    sample_rate=self.sample_rate,
                    out_format=self.out_format,
                )
            except Exception as exc:  # ffmpeg/pydub failure
                return self._handle_total_failure(text_ar, text_en, exc, stale_fallback)

        self.last_good_path = final_path
        return AnnouncementAudio(
            path=final_path,
            cached=(ar_seg.cached and en_seg.cached),
            is_stale=False,
            ar_engine=ar_seg.engine, ar_voice=ar_seg.voice,
            en_engine=en_seg.engine, en_voice=en_seg.voice,
        )

    def _handle_total_failure(
        self, text_ar: str, text_en: str, exc: Exception, stale_fallback: bool
    ) -> AnnouncementAudio:
        msg = f"TTS synthesis failed for announcement: {exc}"
        self._alert(msg)
        if stale_fallback and self.last_good_path and os.path.exists(self.last_good_path):
            log.error("%s — using STALE last-good audio (opt-in)", msg)
            return AnnouncementAudio(
                path=self.last_good_path, cached=True, is_stale=True,
                ar_engine="stale", ar_voice="", en_engine="stale", en_voice="",
            )
        raise TTSAllFailed(msg) from exc

    def _alert(self, message: str) -> None:
        log.error(message)
        if self.alert_cb:
            try:
                self.alert_cb(message)
            except Exception:  # never let alerting break the pipeline
                log.exception("alert callback raised")

    # -- pre-generation ----------------------------------------------------
    def pregenerate(self, texts: list[str], lang: str = "ar") -> dict[str, int]:
        """Warm the segment cache for static fragments. Returns a small summary
        ``{'ok': n, 'failed': n, 'skipped': n}``. Failures are logged, not raised
        (startup pre-gen must never crash the service)."""
        order = self._arabic_order() if lang == "ar" else self._english_order()
        ok = failed = skipped = 0
        for text in texts:
            if not text or not text.strip():
                continue
            engine, voice = order[0]
            path = self._segment_path(text, engine, voice)
            if os.path.exists(path) and os.path.getsize(path) > 0:
                skipped += 1
                continue
            try:
                self._synthesize_segment(text, order)
                ok += 1
            except TTSError as exc:
                failed += 1
                log.warning("pre-generation failed for %r: %s", text[:30], exc)
        log.info("pre-generation: ok=%d skipped=%d failed=%d", ok, skipped, failed)
        return {"ok": ok, "failed": failed, "skipped": skipped}


__all__ = ["TTSEngine", "SegmentResult", "AnnouncementAudio"]
