"""測試用的假元件：行為簡單、可預測，不需要真模型。"""
import numpy as np


class EnergyVad:
    """frame RMS > 0.01 視為說話。"""

    frame_size = 512

    def speech_prob(self, frame: np.ndarray) -> float:
        return 0.9 if float(np.sqrt(np.mean(frame**2))) > 0.01 else 0.0

    def reset(self) -> None:
        pass


def sine(seconds: float, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(16000 * seconds)) / 16000
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(16000 * seconds), np.float32)


def concat(*parts: np.ndarray) -> np.ndarray:
    return np.concatenate(parts).astype(np.float32)


def feed_all(segmenter, audio: np.ndarray, chunk: int = 1600) -> list:
    """每次餵 100 ms，最後 flush。"""
    out = []
    for i in range(0, len(audio), chunk):
        out += segmenter.feed(audio[i : i + chunk])
    return out + segmenter.flush()


# ---- Pipeline 用 ----
import time as _time

from livetranslate.audio.source import AudioSourceError
from livetranslate.translator import TranslationError
from livetranslate.types import Segment, Transcript


class ListSource:
    """依序送出事先給的區塊；error_at=N 時第 N 次 read 拋出 AudioSourceError。"""

    def __init__(self, chunks, error_at: int | None = None, endless: bool = False):
        self.chunks = list(chunks)
        self.error_at = error_at
        self.endless = endless
        self.finished = False
        self.reads = 0
        self.stopped = False

    def start(self):
        pass

    def read(self, timeout):
        self.reads += 1
        if self.error_at is not None and self.reads >= self.error_at:
            raise AudioSourceError("找不到播放裝置，請重新選擇音源")
        if self.chunks:
            return self.chunks.pop(0)
        if self.endless:
            _time.sleep(min(timeout, 0.05))
            return None
        self.finished = True
        return None

    def stop(self):
        self.stopped = True
        self.finished = True


def numbered_chunks(n: int):
    """第 i 塊的內容全是 i，PassSegmenter 會把它變成第 i 句。"""
    return [np.full(160, i, np.float32) for i in range(n)]


class PassSegmenter:
    """每一塊就是一句。"""

    def feed(self, chunk):
        return [Segment(audio=chunk, start=float(chunk[0]), end=float(chunk[0]) + 1, ended_at=_time.monotonic())]

    def flush(self):
        return []


class FakeTranscriber:
    def __init__(self, delay: float = 0.0, language: str = "en", text: str | None = None):
        self.delay, self.language, self.text = delay, language, text
        self.calls = 0

    def transcribe(self, seg):
        self.calls += 1
        if self.delay:
            _time.sleep(self.delay)
        text = self.text if self.text is not None else f"seg{int(seg.audio[0])}"
        return Transcript(text, self.language, seg.start, seg.end, seg.ended_at, seq=seg.seq)


class FakeTranslator:
    def __init__(self, delay: float = 0.0, fail: bool = False):
        self.delay, self.fail = delay, fail
        self.calls = 0

    def translate(self, text):
        self.calls += 1
        if self.delay:
            _time.sleep(self.delay)
        if self.fail:
            raise TranslationError("連不上翻譯伺服器")
        return f"譯:{text}"
