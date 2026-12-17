"""語音辨識：faster-whisper。"""
import re
from pathlib import Path

import numpy as np

from .types import Segment, Transcript

# Whisper 在沒有語音或只有音樂時常冒出的固定句子
_HALLUCINATIONS = {
    "thank you",
    "thank you very much",
    "thanks for watching",
    "thank you for watching",
    "thank you so much for watching",
    "please subscribe",
    "subscribe to my channel",
    "you",
    "bye",
    "bye bye",
    "so",
    "okay",
}


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z' ]", " ", text.lower()).split())


def is_hallucination(text: str) -> bool:
    return _norm(text) in _HALLUCINATIONS


def is_non_speech_marker(text: str) -> bool:
    """「Music」「[Music]」「♪♪」：Whisper 聽到純伴奏時輸出的標記。"""
    return re.sub(r"[\W_]+", "", text).lower() in {"", "music"}  # \W 不含中日文字


class Transcriber:
    def __init__(
        self,
        model: str,
        device: str,
        compute_type: str,
        language: str | None = "en",
        download_root: Path | None = None,
        warmup: bool = True,
    ) -> None:
        if device == "cuda":
            from .hardware import setup_cuda_dlls

            setup_cuda_dlls()
        from faster_whisper import WhisperModel

        self.language = language
        self.model = WhisperModel(
            model,
            device=device,
            compute_type=compute_type,
            download_root=str(download_root) if download_root else None,
        )
        if warmup:  # CUDA 第一次推論要十幾秒（Task 0 實測），先在開始前做掉
            self._run(np.zeros(16000, np.float32))

    def _run(self, audio: np.ndarray):
        segments, info = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        return list(segments), info

    def transcribe(self, seg: Segment) -> Transcript | None:
        segments, info = self._run(seg.audio)
        kept = [
            s for s in segments
            if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)  # Whisper 的「沒有語音」判斷
        ]
        text = " ".join(s.text.strip() for s in kept).strip()
        if not text or is_non_speech_marker(text):
            return None
        if is_hallucination(text) and all(s.no_speech_prob > 0.2 for s in kept):
            return None
        return Transcript(
            text=text,
            language=info.language or (self.language or "en"),
            start=seg.start,
            end=seg.end,
            ended_at=seg.ended_at,
            seq=seg.seq,
        )
