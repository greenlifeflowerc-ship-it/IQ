"""Audio post-processing (BUILD_SPEC §8): loudness normalize, chime generation,
and concatenation of ``chime → Arabic → gap → English`` into one file.

Uses pydub (which shells out to ffmpeg — ffmpeg must be on PATH). Kept free of
any TTS/engine imports so it can be used and tested standalone.
"""
from __future__ import annotations

import os

try:
    from pydub import AudioSegment
    from pydub.generators import Sine
    _IMPORT_ERROR: Exception | None = None
except Exception as exc:  # pragma: no cover - dependency guard
    AudioSegment = None  # type: ignore
    Sine = None  # type: ignore
    _IMPORT_ERROR = exc


def _require_pydub() -> None:
    if AudioSegment is None:
        raise RuntimeError(f"pydub/ffmpeg unavailable: {_IMPORT_ERROR}")


def make_chime(out_path: str, sample_rate: int = 44100) -> str:
    """Generate a pleasant two-tone attention chime and write it to ``out_path``.

    An ascending G5→C6 bi-tone with short fades to avoid clicks — evocative of a
    typical airport PA attention tone without infringing any specific jingle.
    """
    _require_pydub()
    tone1 = Sine(784).to_audio_segment(duration=260).fade_in(8).fade_out(120)   # G5
    tone2 = Sine(1047).to_audio_segment(duration=380).fade_in(8).fade_out(220)  # C6
    gap = AudioSegment.silent(duration=70, frame_rate=sample_rate)
    chime = (tone1 + gap + tone2)
    chime = chime.set_frame_rate(sample_rate).set_channels(1)
    chime = chime.apply_gain(-3.0)  # leave a little headroom
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    chime.export(out_path, format="wav")
    return out_path


def normalize_to_dbfs(segment, target_dbfs: float):
    """Return ``segment`` gained so its average level meets ``target_dbfs``.

    Silence (``-inf`` dBFS) is returned unchanged to avoid a divide-by-nothing.
    """
    if segment.dBFS == float("-inf"):
        return segment
    return segment.apply_gain(target_dbfs - segment.dBFS)


def build_announcement_audio(
    *,
    chime_path: str | None,
    ar_path: str,
    en_path: str,
    out_path: str,
    gap_ms: int = 500,
    target_dbfs: float = -16.0,
    sample_rate: int = 44100,
    out_format: str = "wav",
    mono: bool = True,
) -> str:
    """Normalize AR/EN segments, prepend the chime, insert a gap, concat, export.

    Layout: ``chime → AR → <gap_ms silence> → EN``. Returns ``out_path``.
    """
    _require_pydub()

    ar = normalize_to_dbfs(AudioSegment.from_file(ar_path), target_dbfs)
    en = normalize_to_dbfs(AudioSegment.from_file(en_path), target_dbfs)

    combined = AudioSegment.silent(duration=0, frame_rate=sample_rate)
    if chime_path and os.path.exists(chime_path):
        combined += AudioSegment.from_file(chime_path)
    combined += ar
    combined += AudioSegment.silent(duration=gap_ms, frame_rate=sample_rate)
    combined += en

    combined = combined.set_frame_rate(sample_rate)
    if mono:
        combined = combined.set_channels(1)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".part"
    combined.export(tmp, format=out_format)
    os.replace(tmp, out_path)
    return out_path


def _cli(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Audio post-processing utilities")
    parser.add_argument("--make-chime", metavar="PATH", help="generate a chime WAV at PATH")
    parser.add_argument("--sample-rate", type=int, default=44100)
    args = parser.parse_args(argv)

    if args.make_chime:
        path = make_chime(args.make_chime, sample_rate=args.sample_rate)
        print(f"chime written to {path}")
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli())


__all__ = ["make_chime", "normalize_to_dbfs", "build_announcement_audio"]
