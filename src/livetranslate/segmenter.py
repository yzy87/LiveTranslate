"""用 VAD 把連續音訊切成「一句話」。

規則：停頓 silence_ms 就切；單句（含前後補白）最長 max_seconds 強制切；
說話部分短於 min_seconds 的聲音丟掉（咳嗽、按鍵聲）；
有聲音但 fallback_seconds 內都沒偵測到人聲（歌曲）時，整段送去辨識。
"""
import math
import time
from collections import deque
from pathlib import Path
from typing import Protocol

import numpy as np

from .types import Segment

SR = 16000


class VadModel(Protocol):
    frame_size: int

    def speech_prob(self, frame: np.ndarray) -> float: ...

    def reset(self) -> None: ...


def _silero_path() -> Path:
    import faster_whisper

    return Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"


class SileroVad:
    """faster-whisper 內附的 Silero VAD v6（ONNX，不需要 PyTorch），逐 frame 串流推論。"""

    frame_size = 512
    _context = 64

    def __init__(self, path: Path | None = None) -> None:
        import onnxruntime

        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self._session = onnxruntime.InferenceSession(
            str(path or _silero_path()), providers=["CPUExecutionProvider"], sess_options=opts
        )
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._prev = np.zeros(self._context, np.float32)

    def speech_prob(self, frame: np.ndarray) -> float:
        x = np.concatenate([self._prev, frame.astype(np.float32, copy=False)])[None, :]
        out, self._h, self._c = self._session.run(None, {"input": x, "h": self._h, "c": self._c})
        self._prev = frame[-self._context :].astype(np.float32, copy=True)
        return float(np.asarray(out).reshape(-1)[0])


class Segmenter:
    def __init__(
        self,
        vad: VadModel,
        threshold: float = 0.5,
        silence_ms: int = 500,
        max_seconds: float = 8.0,
        min_seconds: float = 0.3,
        pad_ms: int = 200,
        fallback_seconds: float = 6.0,
    ) -> None:
        self.vad = vad
        self.threshold = threshold
        self.neg_threshold = max(threshold - 0.15, 0.01)  # 遲滯：結束門檻較低，避免句中抖動被切斷
        n = vad.frame_size
        self._n = n
        self._silence_frames = max(1, round(silence_ms / 1000 * SR / n))
        self._pad_frames = max(0, round(pad_ms / 1000 * SR / n))
        self._max_samples = int(max_seconds * SR)
        self._min_speech_frames = max(1, round(min_seconds * SR / n))
        self._pending = np.zeros(0, np.float32)
        self._pre: deque[np.ndarray] = deque(maxlen=self._pad_frames or 1)
        self._pos = 0  # 已處理的 frame 數 × n = 目前時間（取樣點）
        # 歌曲的人聲蓋在伴奏下，Silero VAD 幾乎都判為「不是人聲」，但 Whisper 聽得懂。
        # 有聲音卻這麼久都沒偵測到人聲時，整段直接送去辨識，由 Whisper 判斷有沒有人聲。
        self._fallback_frames = max(1, math.ceil(fallback_seconds * SR / n))
        self._idle: list[np.ndarray] = []
        self._idle_start = 0
        self._seq = 0  # 每一句（含強制切的下一段、固定段）+1，從 1 開始
        self._reset_segment()

    def _reset_segment(self) -> None:
        self._active = False
        self._frames: list[np.ndarray] = []
        self._start = 0  # 取樣點
        self._speech_frames = 0
        self._trailing = 0  # 句尾連續靜音 frame 數

    def feed(self, chunk: np.ndarray) -> list[Segment]:
        self._pending = np.concatenate([self._pending, np.asarray(chunk, np.float32).reshape(-1)])
        out: list[Segment] = []
        n = self._n
        while len(self._pending) >= n:
            frame, self._pending = self._pending[:n], self._pending[n:]
            seg = self._process(frame)
            if seg is not None:
                out.append(seg)
        return out

    def _process(self, frame: np.ndarray) -> Segment | None:
        prob = self.vad.speech_prob(frame)
        t = self._pos
        self._pos += self._n
        if not self._active:
            if prob >= self.threshold:
                pre = list(self._pre) if self._pad_frames else []
                self._active = True
                self._seq += 1
                self._frames = pre + [frame]
                self._start = t - len(pre) * self._n
                self._speech_frames = 1
                self._trailing = 0
                self._pre.clear()
                self._idle = []
                return None
            if self._pad_frames:
                self._pre.append(frame)
            return self._idle_frame(frame, t)

        self._frames.append(frame)
        if prob >= self.neg_threshold:
            self._speech_frames += 1
            self._trailing = 0
        else:
            self._trailing += 1

        if self._trailing >= self._silence_frames:
            keep = len(self._frames) - self._trailing + min(self._trailing, self._pad_frames)
            return self._emit(keep, continue_speech=False)
        if len(self._frames) * self._n >= self._max_samples:
            return self._emit(len(self._frames), continue_speech=True)
        return None

    def _idle_frame(self, frame: np.ndarray, t: int) -> Segment | None:
        if not self._idle:
            self._idle_start = t
        self._idle.append(frame)
        if len(self._idle) < self._fallback_frames:
            return None
        audio = np.concatenate(self._idle)
        self._idle = []
        if not np.any(audio):  # 沒有聲音在播時 loopback 補的是全 0，不送
            return None
        self._seq += 1
        return Segment(
            audio=audio,
            start=self._idle_start / SR,
            end=(self._idle_start + len(audio)) / SR,
            ended_at=time.monotonic(),
            seq=self._seq,
        )

    def _emit(self, keep_frames: int, continue_speech: bool) -> Segment | None:
        frames = self._frames[:keep_frames]
        speech = self._speech_frames
        start = self._start
        seq = self._seq
        if continue_speech:  # 強制切：下一段緊接著開始，算新的一句
            self._seq += 1
            self._frames = []
            self._start = start + keep_frames * self._n
            self._speech_frames = 0
            self._trailing = 0
        else:
            self._reset_segment()
            if self._pad_frames:  # 清掉前補白緩衝，下一句的前補白從之後的音訊重新累積
                self._pre.clear()
        if speech < self._min_speech_frames or not frames:
            return None
        audio = np.concatenate(frames)
        return Segment(
            audio=audio,
            start=start / SR,
            end=(start + len(audio)) / SR,
            ended_at=time.monotonic(),
            seq=seq,
        )

    def partial(self) -> Segment | None:
        """正在講的這句到目前為止的音訊（含前補白）；不在講話時回傳 None。"""
        if not self._active or not self._frames:
            return None
        audio = np.concatenate(self._frames)
        return Segment(
            audio=audio,
            start=self._start / SR,
            end=(self._start + len(audio)) / SR,
            ended_at=time.monotonic(),
            seq=self._seq,
        )

    def flush(self) -> list[Segment]:
        """音源結束時呼叫：把還沒結束的句子送出。"""
        seg = None
        if self._active and self._frames:
            keep = len(self._frames) - self._trailing + min(self._trailing, self._pad_frames)
            seg = self._emit(keep, continue_speech=False)
        self._reset_segment()
        self._idle = []
        self._pending = np.zeros(0, np.float32)
        self.vad.reset()
        return [seg] if seg is not None else []
