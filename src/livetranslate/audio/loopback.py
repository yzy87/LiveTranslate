"""擷取喇叭正在播放的聲音（WASAPI loopback，不需要虛擬音效卡）。"""
import queue
import threading

import numpy as np
import soxr

from .source import TARGET_SR, AudioSourceError, _to_mono

DEVICE_LOST = "找不到播放裝置，請重新選擇音源"


def _loopback_devices(p) -> list[dict]:
    return list(p.get_loopback_device_info_generator())


def list_output_devices() -> list[str]:
    """可擷取的播放裝置名稱（已去掉 [Loopback] 字尾）。"""
    import pyaudiowpatch as pa

    p = pa.PyAudio()
    try:
        return [d["name"].replace(" [Loopback]", "") for d in _loopback_devices(p)]
    finally:
        p.terminate()


class LoopbackSource:
    def __init__(self, device_name: str | None = None) -> None:
        self.device_name = device_name
        self.finished = False
        self._q: queue.Queue[bytes] = queue.Queue(maxsize=500)
        self._p = None
        self._stream = None
        self._resampler = None
        self._channels = 2
        self.device_label = ""
        self._stop_lock = threading.Lock()

    def _pick_device(self, p) -> dict:
        import pyaudiowpatch as pa

        devices = _loopback_devices(p)
        if self.device_name:
            for d in devices:
                if d["name"].replace(" [Loopback]", "") == self.device_name:
                    return d
        wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
        speaker = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        for d in devices:
            if speaker["name"] in d["name"]:
                return d
        raise AudioSourceError(DEVICE_LOST)

    def _callback(self, data, frames, time_info, status):
        import pyaudiowpatch as pa

        try:
            self._q.put_nowait(data)
        except queue.Full:  # 處理不及時丟最舊的，避免記憶體無限增加
            try:
                self._q.get_nowait()
                self._q.put_nowait(data)
            except queue.Empty:
                pass
        return (None, pa.paContinue)

    def start(self) -> None:
        import pyaudiowpatch as pa

        self._p = pa.PyAudio()
        try:
            dev = self._pick_device(self._p)
            sr = int(dev["defaultSampleRate"])
            self._channels = int(dev["maxInputChannels"]) or 2
            self.device_label = dev["name"].replace(" [Loopback]", "")
            self._resampler = soxr.ResampleStream(sr, TARGET_SR, 1, dtype="float32")
            self._stream = self._p.open(
                format=pa.paFloat32,
                channels=self._channels,
                rate=sr,
                input=True,
                input_device_index=dev["index"],
                frames_per_buffer=sr // 20,
                stream_callback=self._callback,
            )
        except AudioSourceError:
            self.stop()
            raise
        except Exception as e:  # PyAudio 的錯誤型別不固定
            self.stop()
            raise AudioSourceError(f"無法開啟播放裝置：{e}") from e

    def read(self, timeout: float) -> np.ndarray | None:
        try:
            data = self._q.get(timeout=timeout)
        except queue.Empty:
            stream = self._stream  # 只讀一次：另一條執行緒可能正在 stop()
            if stream is None:
                return None
            if not stream.is_active():
                raise AudioSourceError(DEVICE_LOST)
            # Windows 沒有聲音在播時不送資料；補上等長的靜音，切句器才會判斷句子結束、時間軸也不會停住
            return np.zeros(int(TARGET_SR * timeout), np.float32)
        mono = _to_mono(np.frombuffer(data, dtype=np.float32), self._channels)
        return self._resampler.resample_chunk(np.ascontiguousarray(mono, dtype=np.float32))

    def stop(self) -> None:
        with self._stop_lock:  # pipeline 出錯與使用者按停止可能同時呼叫
            self._stop_locked()

    def _stop_locked(self) -> None:
        self.finished = True
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:  # 裝置已消失時關閉也可能失敗，忽略
                pass
        p, self._p = self._p, None
        if p is not None:
            p.terminate()
