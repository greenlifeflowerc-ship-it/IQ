"""Tests for tts.postprocess — exercises the real ffmpeg/pydub pipeline."""
import pytest

pydub = pytest.importorskip("pydub")
from pydub import AudioSegment  # noqa: E402
from pydub.generators import Sine  # noqa: E402

from tts import postprocess as pp  # noqa: E402


def _tone(path, freq=440, dur=300, fmt="mp3"):
    Sine(freq).to_audio_segment(duration=dur).export(path, format=fmt)
    return path


def test_make_chime_creates_audible_wav(tmp_path):
    out = str(tmp_path / "chime.wav")
    pp.make_chime(out, sample_rate=44100)
    seg = AudioSegment.from_file(out)
    assert len(seg) > 300              # has real duration (two tones + gap)
    assert seg.frame_rate == 44100
    assert seg.channels == 1
    assert seg.dBFS != float("-inf")   # not silent


def test_normalize_to_dbfs_hits_target(tmp_path):
    quiet = Sine(440).to_audio_segment(duration=500).apply_gain(-40)
    louder = pp.normalize_to_dbfs(quiet, -16.0)
    assert louder.dBFS == pytest.approx(-16.0, abs=0.5)


def test_normalize_silence_is_safe():
    silence = AudioSegment.silent(duration=200)
    # Must not raise or produce NaN gain on -inf dBFS input.
    out = pp.normalize_to_dbfs(silence, -16.0)
    assert out.dBFS == float("-inf")


def test_build_announcement_layout_and_duration(tmp_path):
    chime = str(tmp_path / "chime.wav")
    pp.make_chime(chime)
    chime_ms = len(AudioSegment.from_file(chime))

    ar = _tone(str(tmp_path / "ar.mp3"), 500, 600)
    en = _tone(str(tmp_path / "en.mp3"), 660, 500)
    out = str(tmp_path / "final.wav")

    pp.build_announcement_audio(
        chime_path=chime, ar_path=ar, en_path=en, out_path=out,
        gap_ms=500, target_dbfs=-16.0, sample_rate=44100,
    )
    final = AudioSegment.from_file(out)
    expected = chime_ms + 600 + 500 + 500  # chime + AR + gap + EN
    # ffmpeg/mp3 framing adds a few ms of slack.
    assert abs(len(final) - expected) < 120
    assert final.frame_rate == 44100
    assert final.channels == 1


def test_build_announcement_without_chime(tmp_path):
    ar = _tone(str(tmp_path / "ar.mp3"), 500, 400)
    en = _tone(str(tmp_path / "en.mp3"), 660, 400)
    out = str(tmp_path / "final.wav")
    pp.build_announcement_audio(
        chime_path=None, ar_path=ar, en_path=en, out_path=out,
        gap_ms=300, target_dbfs=-16.0, sample_rate=44100,
    )
    final = AudioSegment.from_file(out)
    assert abs(len(final) - (400 + 300 + 400)) < 120
