import numpy as np
import pytest

from livetranslate.segmenter import Segmenter, SileroVad
from tests.conftest import load
from tests.fakes import EnergyVad, concat, feed_all, silence, sine


def test_silence_yields_no_segments():
    assert feed_all(Segmenter(EnergyVad()), silence(30.0)) == []


def test_speech_then_pause_yields_one_segment():
    segs = feed_all(Segmenter(EnergyVad()), concat(sine(2.0), silence(1.0)))
    assert len(segs) == 1 and 2.0 <= segs[0].end - segs[0].start <= 2.6


def test_segment_audio_matches_times():
    segs = feed_all(Segmenter(EnergyVad()), concat(silence(1.0), sine(2.0), silence(1.0)))
    s = segs[0]
    assert s.audio.dtype == np.float32
    assert abs(len(s.audio) / 16000 - (s.end - s.start)) < 1e-6
    assert 0.7 <= s.start <= 1.0  # 前面補了約 0.2 秒


def test_two_sentences_split_by_pause():
    segs = feed_all(Segmenter(EnergyVad()), concat(sine(1.5), silence(1.0), sine(1.5), silence(1.0)))
    assert len(segs) == 2 and segs[0].end <= segs[1].start


def test_short_pause_does_not_split():
    segs = feed_all(Segmenter(EnergyVad()), concat(sine(1.5), silence(0.2), sine(1.5), silence(1.0)))
    assert len(segs) == 1


def test_sound_without_detected_speech_sent_in_fixed_windows():
    """歌曲：伴奏一進來 Silero VAD 分數幾乎是 0（實測 JVKE《her》186 秒沒切出任何句子），
    但辨識模型其實聽得懂歌詞。有聲音卻一直沒偵測到人聲時，每 6 秒送一段。"""
    music = sine(13.0, amp=0.005)  # EnergyVad 視為「不是人聲」，但不是靜音
    segs = feed_all(Segmenter(EnergyVad()), music)
    assert len(segs) == 2
    assert segs[0].start == 0.0 and segs[1].start == pytest.approx(segs[0].end)
    assert all(s.end - s.start == pytest.approx(6.0, abs=0.05) for s in segs)


def test_digital_silence_not_sent_in_fixed_windows():
    assert feed_all(Segmenter(EnergyVad()), silence(20.0)) == []


def test_speech_after_unrecognised_sound_still_segmented():
    segs = feed_all(Segmenter(EnergyVad()), concat(sine(3.0, amp=0.005), sine(2.0), silence(1.0)))
    assert len(segs) == 1 and 2.0 <= segs[0].end - segs[0].start <= 2.6


def test_long_speech_cut_at_max_seconds():
    segs = feed_all(Segmenter(EnergyVad()), sine(20.0))
    assert all(s.end - s.start <= 8.0 + 1e-6 for s in segs)
    assert sum(s.end - s.start for s in segs) >= 19.0


def test_short_blip_ignored():
    assert feed_all(Segmenter(EnergyVad()), concat(sine(0.1), silence(1.0))) == []


@pytest.mark.slow
def test_silero_detects_real_speech(fixture_wav):
    assert len(feed_all(Segmenter(SileroVad()), load(fixture_wav))) >= 1


@pytest.mark.slow
def test_silero_detects_quiet_speech(fixture_wav):
    """系統音量很小時（Task 0 實測峰值約 0.007）也要切得出句子。"""
    audio = load(fixture_wav)
    quiet = audio / np.abs(audio).max() * 0.007
    assert len(feed_all(Segmenter(SileroVad()), quiet)) >= 1


@pytest.mark.slow
def test_silero_ignores_silence():
    assert feed_all(Segmenter(SileroVad()), silence(10.0)) == []


# ---- 邊講邊顯示：句子編號與講到一半的音訊 ----

def test_partial_none_when_idle():
    s = Segmenter(EnergyVad())
    s.feed(silence(1.0))
    assert s.partial() is None


def test_partial_grows_then_matches_final():
    s = Segmenter(EnergyVad())
    assert s.feed(sine(1.5)) == []
    p = s.partial()
    assert p.seq == 1 and p.start == 0.0
    assert 1.4 <= p.end - p.start <= 1.6
    final = s.feed(silence(1.0))
    assert len(final) == 1 and final[0].seq == 1 and final[0].start == p.start
    assert s.partial() is None


def test_forced_cut_starts_new_seq():
    s = Segmenter(EnergyVad())
    segs = []
    for i in range(0, 20 * 16000, 1600):
        segs += s.feed(sine(20.0)[i:i + 1600])
    assert [x.seq for x in segs] == [1, 2]
    assert s.partial().seq == 3
