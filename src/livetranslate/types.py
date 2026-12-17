"""各元件之間傳遞的資料型別。"""
from dataclasses import dataclass, field
from typing import Literal

import numpy as np


@dataclass(frozen=True, eq=False)
class Segment:
    """切好的一句話音訊。"""

    audio: np.ndarray  # float32, 16 kHz, mono
    start: float  # 秒，相對於開始擷取
    end: float
    ended_at: float  # time.monotonic()：切出這句的時刻，用來算延遲
    seq: int = 0  # 句子編號：同一句講到一半的音訊與最終那段相同


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str  # ISO 639-1，例如 "en"、"zh"
    start: float
    end: float
    ended_at: float
    seq: int = 0


@dataclass(frozen=True)
class SubtitleLine:
    source: str
    translation: str | None  # None = 翻譯失敗
    language: str
    start: float
    end: float
    latency: float  # 秒：顯示時 monotonic - ended_at
    seq: int = 0


@dataclass
class PipelineStatus:
    state: Literal["idle", "running", "stopping", "error"]
    message: str = ""
    skipped: int = 0  # 因延遲過大而丟掉的句子數
    latencies: list[float] = field(default_factory=list)  # 最近 20 句
