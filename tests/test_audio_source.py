import time

import numpy as np
import soundfile as sf

from livetranslate.audio.source import WavFileSource, resample_to_16k_mono


def test_resample_48k_stereo_to_16k_mono():
    t = np.arange(48000) / 48000
    stereo = np.stack([np.sin(2 * np.pi * 440 * t)] * 2, axis=1).astype(np.float32).reshape(-1)
    out = resample_to_16k_mono(stereo, 48000, 2)
    assert out.dtype == np.float32 and abs(len(out) - 16000) <= 16


def test_resample_16k_mono_passthrough():
    x = np.random.default_rng(0).standard_normal(1600).astype(np.float32)
    assert np.array_equal(resample_to_16k_mono(x, 16000, 1), x)


def test_wav_source_reads_all_samples(fixture_wav):
    src = WavFileSource(fixture_wav)
    src.start()
    chunks = []
    while (c := src.read(0.1)) is not None:
        chunks.append(c)
    assert src.finished
    assert all(c.dtype == np.float32 for c in chunks)
    assert abs(sum(map(len, chunks)) - sf.info(fixture_wav).frames) <= 16


def test_wav_source_resamples_stereo(tmp_path):
    p = tmp_path / "s.wav"
    sf.write(p, np.zeros((44100, 2), np.float32), 44100)  # 1 秒、44.1 kHz 雙聲道
    src = WavFileSource(p)
    src.start()
    total = 0
    while (c := src.read(0.1)) is not None:
        total += len(c)
    assert abs(total - 16000) <= 16


def test_wav_source_realtime_paces(fixture_wav):
    src = WavFileSource(fixture_wav, realtime=True, chunk_ms=100)
    src.start()
    t = time.monotonic()
    for _ in range(5):
        src.read(1.0)
    assert time.monotonic() - t >= 0.35  # 5 塊 × 100 ms，至少照實際時間送出


class _FakeStream:
    def __init__(self, active=True):
        self.active = active

    def is_active(self):
        return self.active


def _loopback_with(stream):
    from livetranslate.audio.loopback import LoopbackSource

    src = LoopbackSource()
    src._stream = stream
    return src


def test_loopback_silence_returns_zeros_of_elapsed_time():
    """Windows 沒有聲音在播時不送任何資料（2026-12-15 實測 3 秒收到 0 塊）。
    要補上等長的靜音，切句器才知道句子結束了，影片暫停時最後一句才會出現。"""
    out = _loopback_with(_FakeStream(active=True)).read(0.1)
    assert out is not None and out.dtype == np.float32
    assert len(out) == 1600 and not out.any()


def test_loopback_inactive_stream_raises():
    import pytest

    from livetranslate.audio.source import AudioSourceError

    with pytest.raises(AudioSourceError):
        _loopback_with(_FakeStream(active=False)).read(0.05)


def test_loopback_stopped_returns_none():
    assert _loopback_with(None).read(0.05) is None
