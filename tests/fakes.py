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
