import re
import time

import jiwer
import numpy as np
import pytest

from livetranslate import hardware
from livetranslate.types import Segment
from tests.conftest import expected, fixture, load


def segment_from(audio_or_path) -> Segment:
    audio = load(audio_or_path) if not isinstance(audio_or_path, np.ndarray) else audio_or_path
    return Segment(audio=audio, start=0.0, end=len(audio) / 16000, ended_at=time.monotonic())


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9' ]", " ", text.lower()).split())


def test_detect_device_returns_known_value():
    assert hardware.detect_device() in ("cuda", "cpu")


def test_detect_device_falls_back_to_cpu_on_error(monkeypatch):
    def boom():
        raise RuntimeError("no driver")

    monkeypatch.setattr(hardware, "_cuda_device_count", boom)
    assert hardware.detect_device() == "cpu"


def test_detect_device_cpu_when_cublas_missing(monkeypatch):
    monkeypatch.setattr(hardware, "_cuda_device_count", lambda: 1)
    monkeypatch.setattr(hardware, "_cuda_libs_loadable", lambda: False)
    assert hardware.detect_device() == "cpu"


def test_is_hallucination():
    from livetranslate.transcriber import is_hallucination

    assert is_hallucination(" Thank you.")
    assert is_hallucination("Thanks for watching!")
    assert not is_hallucination("Thank you for coming to the lecture today.")


def test_music_markers_are_not_subtitles():
    """固定窗送純伴奏時，Whisper 會輸出「Music」「♪」這類標記，不是字幕。"""
    from livetranslate.transcriber import is_non_speech_marker

    assert is_non_speech_marker(" Music")
    assert is_non_speech_marker("[Music]")
    assert is_non_speech_marker("♪♪")
    assert not is_non_speech_marker("Music is my life")
    assert not is_non_speech_marker("我今天很開心。")  # 自動判斷語言時的中文不能被丟掉


@pytest.mark.slow
def test_transcribes_fixture():
    from livetranslate.transcriber import Transcriber

    t = Transcriber("tiny.en", "cpu", "int8")
    out = t.transcribe(segment_from(fixture("en_1.wav")))
    assert jiwer.wer(_norm(expected("en_1")["en"]), _norm(out.text)) < 0.5
    assert out.language == "en"


@pytest.mark.slow
def test_quiet_audio_still_transcribed():
    """loopback 實測峰值只有 0.007，不能因為音量小就丟掉。"""
    from livetranslate.transcriber import Transcriber

    audio = load(fixture("en_1.wav"))
    quiet = audio / np.abs(audio).max() * 0.007
    out = Transcriber("tiny.en", "cpu", "int8").transcribe(segment_from(quiet))
    assert out is not None and "traffic" in out.text.lower()


@pytest.mark.slow
def test_empty_text_returns_none():
    from livetranslate.transcriber import Transcriber

    t = Transcriber("tiny.en", "cpu", "int8")
    assert t.transcribe(segment_from(np.zeros(16000, np.float32))) is None


@pytest.mark.slow
def test_auto_language_reports_language():
    from livetranslate.transcriber import Transcriber

    t = Transcriber("tiny", "cpu", "int8", language=None)
    assert t.transcribe(segment_from(fixture("en_1.wav"))).language == "en"
