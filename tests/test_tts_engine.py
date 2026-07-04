"""Tests for tts.engine — primary/fallback orchestration, caching, alerts.

APIs are mocked (no network, no spend). Mock engines write *real* short tones so
the post-processing pipeline runs for real end-to-end.
"""
import os

import pytest

pytest.importorskip("pydub")
from pydub.generators import Sine  # noqa: E402

from tts.engine import TTSEngine  # noqa: E402
from tts.errors import TTSAllFailed, TTSQuotaError  # noqa: E402


def _write_tone(out_path, freq=440, dur=180):
    ext = os.path.splitext(out_path)[1].lstrip(".") or "mp3"
    Sine(freq).to_audio_segment(duration=dur).export(out_path, format=ext)


class Recorder:
    def __init__(self):
        self.el = 0
        self.edge = 0


@pytest.fixture
def rec():
    return Recorder()


@pytest.fixture
def make_engine(tmp_path):
    def _make(**kw):
        params = dict(
            cache_dir=str(tmp_path / "cache"),
            chime_path=str(tmp_path / "assets" / "chime.wav"),
            primary="elevenlabs",
            fallback="edge",
            elevenlabs_key="test-key",
            elevenlabs_voice="test-voice",
        )
        params.update(kw)
        return TTSEngine(**params)
    return _make


def _patch_el(monkeypatch, rec, *, fail=False, freq=500):
    def fake(text, voice_id, out_path, *, api_key=None, model=None):
        rec.el += 1
        if fail:
            raise TTSQuotaError("mock quota")
        _write_tone(out_path, freq=freq)
    monkeypatch.setattr("tts.elevenlabs_tts.synthesize", fake)


def _patch_edge(monkeypatch, rec, *, fail=False, freq=660):
    def fake(text, voice, out_path):
        rec.edge += 1
        if fail:
            raise TTSQuotaError("mock edge fail")
        _write_tone(out_path, freq=freq)
    monkeypatch.setattr("tts.edge_tts.synthesize_sync", fake)


# --- engine selection ------------------------------------------------------

def test_arabic_uses_primary_when_available(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    eng = make_engine()
    seg = eng.synthesize_arabic("مرحبا")
    assert seg.engine == "elevenlabs"
    assert rec.el == 1 and rec.edge == 0


def test_arabic_falls_back_on_primary_failure(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec, fail=True)
    _patch_edge(monkeypatch, rec)
    eng = make_engine()
    seg = eng.synthesize_arabic("مرحبا")
    assert seg.engine == "edge"
    assert rec.el == 1 and rec.edge == 1


def test_no_key_skips_elevenlabs(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    eng = make_engine(elevenlabs_key=None)
    seg = eng.synthesize_arabic("مرحبا")
    assert seg.engine == "edge"
    assert rec.el == 0 and rec.edge == 1


def test_english_always_edge(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    eng = make_engine()
    seg = eng.synthesize_english("Hello")
    assert seg.engine == "edge"
    assert seg.voice == "en-US-GuyNeural"
    assert rec.el == 0 and rec.edge == 1


# --- caching ---------------------------------------------------------------

def test_segment_cache_hit(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    eng = make_engine()
    first = eng.synthesize_arabic("مرحبا")
    assert first.cached is False
    second = eng.synthesize_arabic("مرحبا")
    assert second.cached is True
    assert rec.el == 1  # engine not called again


# --- announcement pipeline -------------------------------------------------

def test_announcement_end_to_end_and_cache(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    eng = make_engine()
    ann = eng.synthesize_announcement("نص عربي", "english text")
    assert os.path.exists(ann.path) and ann.path.endswith(".wav")
    assert ann.is_stale is False
    assert ann.ar_engine == "elevenlabs" and ann.en_engine == "edge"

    # Second identical call → fast-path final cache hit, no new synth.
    calls_before = (rec.el, rec.edge)
    ann2 = eng.synthesize_announcement("نص عربي", "english text")
    assert ann2.cached is True
    assert (rec.el, rec.edge) == calls_before


def test_announcement_total_failure_alerts_and_raises(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec, fail=True)
    _patch_edge(monkeypatch, rec, fail=True)
    alerts = []
    eng = make_engine(alert_cb=alerts.append)
    with pytest.raises(TTSAllFailed):
        eng.synthesize_announcement("نص", "text")
    assert alerts and "failed" in alerts[0].lower()


def test_stale_fallback_opt_in(monkeypatch, make_engine, rec):
    # First succeed to populate last_good_path.
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    alerts = []
    eng = make_engine(alert_cb=alerts.append)
    good = eng.synthesize_announcement("اول", "first")
    assert good.is_stale is False

    # Now everything fails; a *new* announcement with stale_fallback returns the
    # last good file and alerts.
    _patch_el(monkeypatch, rec, fail=True)
    _patch_edge(monkeypatch, rec, fail=True)
    stale = eng.synthesize_announcement("ثاني", "second", stale_fallback=True)
    assert stale.is_stale is True
    assert stale.path == good.path
    assert alerts  # alert fired


def test_pregenerate_warms_and_skips(monkeypatch, make_engine, rec):
    _patch_el(monkeypatch, rec)
    _patch_edge(monkeypatch, rec)
    eng = make_engine()
    summary = eng.pregenerate(["اِنْتِبَاهْ، رَجَاءً", "شُكْرًا"], lang="ar")
    assert summary["ok"] == 2 and summary["failed"] == 0
    # Second run: all cached → skipped.
    summary2 = eng.pregenerate(["اِنْتِبَاهْ، رَجَاءً", "شُكْرًا"], lang="ar")
    assert summary2["skipped"] == 2 and summary2["ok"] == 0
