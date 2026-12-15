"""把音源、切句、辨識、翻譯串起來。三條執行緒用有上限的佇列連接，不依賴介面。

capture：source → segmenter → 佇列 A
asr    ：A → transcriber → 佇列 B
mt     ：B → translator → 繁體化 → on_line

佇列滿時丟掉最舊的一句（skipped += 1），讓字幕永遠跟著最新的內容，延遲不會越積越多。
"""
import logging
import threading
import time
from collections import deque
from dataclasses import replace
from typing import Callable

from .audio.source import AudioSource, AudioSourceError
from .postprocess import to_traditional
from .translator import TranslationError
from .types import PipelineStatus, SubtitleLine

log = logging.getLogger(__name__)

_POLL = 0.1
_LATENCY_WINDOW = 20


class _DropOldestQueue:
    def __init__(self, maxsize: int) -> None:
        self._items: deque = deque()
        self._max = max(1, maxsize)
        self._cv = threading.Condition()

    def put(self, item) -> bool:
        """放入；滿了就丟最舊的並回傳 True。"""
        with self._cv:
            dropped = False
            if len(self._items) >= self._max:
                self._items.popleft()
                dropped = True
            self._items.append(item)
            self._cv.notify()
            return dropped

    def get(self, timeout: float):
        with self._cv:
            if not self._items:
                self._cv.wait(timeout)
            return self._items.popleft() if self._items else None

    def empty(self) -> bool:
        with self._cv:
            return not self._items


class Pipeline:
    def __init__(
        self,
        source: AudioSource,
        segmenter,
        transcriber,
        translator,
        on_line: Callable[[SubtitleLine], None],
        on_status: Callable[[PipelineStatus], None],
        max_pending: int = 3,
    ) -> None:
        self.source = source
        self.segmenter = segmenter
        self.transcriber = transcriber
        self.translator = translator
        self.on_line = on_line
        self.on_status = on_status
        self._a = _DropOldestQueue(max_pending)
        self._b = _DropOldestQueue(max_pending)
        self._lock = threading.Lock()
        self._status = PipelineStatus(state="idle")
        self._stop = threading.Event()
        self._capture_done = threading.Event()
        self._asr_done = threading.Event()
        self._finished = threading.Event()
        self._closed = False  # stop() 結束後不再送出任何狀態
        self._threads: list[threading.Thread] = []

    # ---- 狀態 ----
    @property
    def status(self) -> PipelineStatus:
        with self._lock:
            return replace(self._status, latencies=list(self._status.latencies))

    def _update(self, **changes) -> None:
        with self._lock:
            if self._closed:
                return
            for k, v in changes.items():
                setattr(self._status, k, v)
            snapshot = replace(self._status, latencies=list(self._status.latencies))
        try:
            self.on_status(snapshot)
        except Exception:  # 介面回呼出錯不能拖垮流程
            log.exception("on_status 回呼失敗")

    def _add_skipped(self) -> None:
        with self._lock:
            skipped = self._status.skipped + 1
        self._update(skipped=skipped)

    # ---- 控制 ----
    def start(self) -> None:
        self._update(state="running", message="", skipped=0, latencies=[])
        self.source.start()
        for name, fn in (("capture", self._capture), ("asr", self._asr), ("mt", self._mt)):
            t = threading.Thread(target=self._guard(fn), name=f"pipeline-{name}", daemon=True)
            self._threads.append(t)
            t.start()

    def _guard(self, fn):
        def run():
            try:
                fn()
            except Exception as e:  # 任何未預期錯誤：停下整條流程並顯示原因
                if self._stop.is_set():  # 停止過程中音源被關閉等，屬正常
                    log.debug("停止時的例外：%s", e)
                    return
                log.exception("pipeline 執行緒錯誤")
                self._fail(f"發生錯誤：{e}")

        return run

    def _fail(self, message: str) -> None:
        self._update(state="error", message=message)
        self._stop.set()
        self._stop_source()
        self._finished.set()

    def _stop_source(self) -> None:
        try:
            self.source.stop()
        except Exception:
            log.exception("停止音源失敗")

    def stop(self, timeout: float = 5.0) -> None:
        if self.status.state == "running":
            self._update(state="stopping")
        self._stop.set()
        self._stop_source()
        deadline = time.monotonic() + timeout
        for t in self._threads:
            t.join(max(0.0, deadline - time.monotonic()))
        # 超過時間還沒結束的 daemon 執行緒就放著，不讓 stop 卡住
        if self.status.state != "error":
            self._update(state="idle")
        with self._lock:
            self._closed = True
        self._finished.set()

    def wait(self, timeout: float | None = None) -> bool:
        """等到音源讀完並處理完（或出錯、被停止）。"""
        return self._finished.wait(timeout)

    # ---- 執行緒 ----
    def _capture(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    chunk = self.source.read(_POLL)
                except AudioSourceError as e:
                    if not self._stop.is_set():
                        self._fail(str(e))
                    return
                if chunk is None:
                    if self.source.finished:
                        for seg in self.segmenter.flush():
                            if self._a.put(seg):
                                self._add_skipped()
                        return
                    continue
                for seg in self.segmenter.feed(chunk):
                    if self._a.put(seg):
                        self._add_skipped()
        finally:
            self._capture_done.set()

    def _asr(self) -> None:
        try:
            while not self._stop.is_set():
                seg = self._a.get(_POLL)
                if seg is None:
                    if self._capture_done.is_set() and self._a.empty():
                        return
                    continue
                tr = self.transcriber.transcribe(seg)
                if tr is not None and not self._stop.is_set():
                    if self._b.put(tr):
                        self._add_skipped()
        finally:
            self._asr_done.set()

    def _mt(self) -> None:
        while not self._stop.is_set():
            tr = self._b.get(_POLL)
            if tr is None:
                if self._asr_done.is_set() and self._b.empty():
                    if self.status.state == "running":
                        self._update(state="idle")
                    self._finished.set()
                    return
                continue
            self._emit(tr)

    def _emit(self, tr) -> None:
        source = tr.text
        if tr.language == "zh":
            source = translation = to_traditional(tr.text)
        elif self.translator is None:
            translation = None
        else:
            try:
                translation = to_traditional(self.translator.translate(tr.text))
                if self.status.message.startswith("翻譯失敗"):
                    self._update(message="")
            except TranslationError as e:
                translation = None
                self._update(message=f"翻譯失敗：{e}")
        if self._stop.is_set():
            return
        latency = max(0.0, time.monotonic() - tr.ended_at)
        line = SubtitleLine(source, translation, tr.language, tr.start, tr.end, latency)
        with self._lock:
            lat = (self._status.latencies + [latency])[-_LATENCY_WINDOW:]
        self._update(latencies=lat)
        try:
            self.on_line(line)
        except Exception:
            log.exception("on_line 回呼失敗")
