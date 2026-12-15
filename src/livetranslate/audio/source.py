"""音訊來源：統一輸出 16 kHz 單聲道 float32 的小區塊。"""
import time
from pathlib import Path
from typing import Protocol

import numpy as np
import soundfile as sf
import soxr

TARGET_SR = 16000


class AudioSourceError(RuntimeError):
    """擷取失敗（例如播放裝置消失）。訊息會直接顯示給使用者。"""


class AudioSource(Protocol):
    finished: bool

    def start(self) -> None: ...

    def read(self, timeout: float) -> np.ndarray | None:
        """回傳下一塊音訊；逾時或已讀完回傳 None；擷取失敗拋出 AudioSourceError。"""

    def stop(self) -> None: ...


def _to_mono(data: np.ndarray, channels: int) -> np.ndarray:
    if channels == 1:
        return data.reshape(-1)
    return data.reshape(-1, channels).mean(axis=1)


def resample_to_16k_mono(data: np.ndarray, sr: int, channels: int) -> np.ndarray:
    mono = _to_mono(np.asarray(data, dtype=np.float32), channels)
    if sr == TARGET_SR:
        return mono.astype(np.float32, copy=False)
    return soxr.resample(mono, sr, TARGET_SR).astype(np.float32, copy=False)


class WavFileSource:
    """讀音檔當作音源，給測試、評測和 --wav 示範用。"""

    def __init__(self, path: Path, realtime: bool = False, chunk_ms: int = 100) -> None:
        self.path = Path(path)
        self.realtime = realtime
        self.chunk = TARGET_SR * chunk_ms // 1000
        self.finished = False
        self._audio: np.ndarray | None = None
        self._pos = 0
        self._t0 = 0.0

    def start(self) -> None:
        data, sr = sf.read(self.path, dtype="float32", always_2d=True)
        self._audio = resample_to_16k_mono(data.reshape(-1), sr, data.shape[1])
        self._pos = 0
        self.finished = False
        self._t0 = time.monotonic()

    def read(self, timeout: float) -> np.ndarray | None:
        if self._audio is None or self._pos >= len(self._audio):
            self.finished = True
            return None
        if self.realtime:
            due = self._t0 + (self._pos + self.chunk) / TARGET_SR
            wait = due - time.monotonic()
            if wait > timeout:
                time.sleep(max(0.0, timeout))
                return None
            if wait > 0:
                time.sleep(wait)
        out = self._audio[self._pos : self._pos + self.chunk]
        self._pos += len(out)
        return out

    def stop(self) -> None:
        self._pos = len(self._audio) if self._audio is not None else 0
        self.finished = True
