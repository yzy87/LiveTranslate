import time

from livetranslate.pipeline import Pipeline
from tests.fakes import (
    FakeTranscriber,
    FakeTranslator,
    ListSource,
    PassSegmenter,
    numbered_chunks,
)


def run(source, transcriber=None, translator=None, max_pending=3, wait=5.0):
    lines, statuses = [], []
    p = Pipeline(
        source,
        PassSegmenter(),
        transcriber or FakeTranscriber(),
        translator if translator is not None else FakeTranslator(),
        on_line=lines.append,
        on_status=statuses.append,
        max_pending=max_pending,
    )
    p.start()
    finished = p.wait(wait)
    return p, lines, statuses, finished


def test_lines_emitted_in_order():
    p, lines, _, finished = run(ListSource(numbered_chunks(3)))
    assert finished
    assert [ln.source for ln in lines] == ["seg0", "seg1", "seg2"]
    assert [ln.translation for ln in lines] == ["譯:seg0", "譯:seg1", "譯:seg2"]
    assert p.status.state == "idle"


def test_translation_failure_emits_source_only():
    p, lines, _, _ = run(ListSource(numbered_chunks(2)), translator=FakeTranslator(fail=True))
    assert [ln.translation for ln in lines] == [None, None]
    assert [ln.source for ln in lines] == ["seg0", "seg1"]
    assert p.status.message.startswith("翻譯失敗")


def test_chinese_skips_translation():
    tr = FakeTranslator()
    _, lines, _, _ = run(ListSource(numbered_chunks(1)), FakeTranscriber(language="zh", text="软件"), tr)
    assert lines[0].translation == "軟體" and lines[0].source == "軟體"
    assert tr.calls == 0


def test_translation_is_traditional():
    class SimplifiedTranslator(FakeTranslator):
        def translate(self, text):
            return "软件和网络"

    _, lines, _, _ = run(ListSource(numbered_chunks(1)), translator=SimplifiedTranslator())
    assert lines[0].translation == "軟體和網路"


def test_no_translator_shows_source_only():
    p = Pipeline(ListSource(numbered_chunks(1)), PassSegmenter(), FakeTranscriber(), None,
                 on_line=(lines := []).append, on_status=lambda s: None)
    p.start()
    assert p.wait(5)
    assert lines[0].source == "seg0" and lines[0].translation is None
    assert not p.status.message.startswith("翻譯失敗")


def test_backlog_drops_oldest():
    p, lines, _, finished = run(
        ListSource(numbered_chunks(8)), translator=FakeTranslator(delay=0.5), max_pending=2, wait=10
    )
    assert finished
    assert p.status.skipped >= 1
    assert lines[-1].source == "seg7"
    assert len(lines) + p.status.skipped == 8


def test_stop_returns_within_timeout():
    p = Pipeline(ListSource(numbered_chunks(5), endless=True), PassSegmenter(), FakeTranscriber(delay=3.0),
                 FakeTranslator(), on_line=lambda ln: None, on_status=lambda s: None)
    p.start()
    time.sleep(0.5)
    t = time.monotonic()
    p.stop(timeout=5)
    assert time.monotonic() - t < 5.5
    assert p.status.state != "running"


def test_stop_stops_source():
    src = ListSource([], endless=True)
    p = Pipeline(src, PassSegmenter(), FakeTranscriber(), FakeTranslator(),
                 on_line=lambda ln: None, on_status=lambda s: None)
    p.start()
    time.sleep(0.2)
    p.stop()
    assert src.stopped and p.status.state == "idle"


def test_source_error_sets_error_status():
    src = ListSource(numbered_chunks(10), error_at=3, endless=True)
    p, lines, statuses, finished = run(src)
    assert finished
    assert p.status.state == "error"
    assert "播放裝置" in p.status.message
    assert src.stopped
    assert any(s.state == "error" for s in statuses)


def test_latency_recorded():
    p, lines, _, _ = run(ListSource(numbered_chunks(25)), max_pending=30)
    assert all(ln.latency >= 0 for ln in lines)
    assert 1 <= len(p.status.latencies) <= 20


def test_status_callback_receives_copies():
    _, _, statuses, _ = run(ListSource(numbered_chunks(3)))
    assert statuses[0].state == "running" and statuses[-1].state == "idle"
    assert statuses[0] is not statuses[-1]


def test_no_status_after_stop_returns():
    """停止後還在跑的翻譯失敗了，也不能再送狀態（否則會干擾使用者剛開始的新流程）。"""
    class SlowFailTranslator(FakeTranslator):
        def translate(self, text):
            time.sleep(1.0)
            raise TranslationError("逾時")

    statuses = []
    p = Pipeline(ListSource(numbered_chunks(1), endless=True), PassSegmenter(), FakeTranscriber(),
                 SlowFailTranslator(), on_line=lambda ln: None, on_status=statuses.append)
    p.start()
    time.sleep(0.3)  # 翻譯正在進行
    p.stop(timeout=0.2)
    n = len(statuses)
    time.sleep(1.5)  # 等翻譯逾時
    assert statuses[n - 1].state == "idle"
    assert statuses[n:] == []


def test_source_error_during_stop_is_not_reported_as_error():
    """停止時音源被關掉，讀取丟出例外屬正常，不能變成「錯誤」狀態。"""
    class ClosingSource(ListSource):
        def read(self, timeout):
            time.sleep(0.1)  # 模擬讀取等待中，此時使用者按停止
            if self.stopped:
                raise OSError("Stream closed")
            return None

    p = Pipeline(ClosingSource([], endless=True), PassSegmenter(), FakeTranscriber(), FakeTranslator(),
                 on_line=lambda ln: None, on_status=lambda s: None)
    p.start()
    time.sleep(0.2)
    p.stop()
    time.sleep(0.3)
    assert p.status.state == "idle"


# ---- 邊講邊顯示英文 ----
import numpy as np  # noqa: E402

from livetranslate.types import Segment, Transcript  # noqa: E402


class GrowingSegmenter:
    """每餵一塊，目前這句就長 0.5 秒；餵到第 final_at 塊時送出 seq 1 的最終段。"""

    def __init__(self, final_at: int):
        self.final_at, self.n = final_at, 0

    def feed(self, chunk):
        self.n += 1
        if self.n == self.final_at:
            return [Segment(np.ones(16000, np.float32), 0.0, 1.0, time.monotonic(), seq=1)]
        return []

    def partial(self):
        if self.n >= self.final_at:
            return None
        return Segment(np.full(self.n * 8000, 0.5, np.float32), 0.0, self.n * 0.5, time.monotonic(), seq=1)

    def flush(self):
        return []


class LenTranscriber:
    """講到一半的音訊回傳「p<秒數>」，最終段回傳 final（final_none=True 時回傳 None）。"""

    language = "en"

    def __init__(self, final_none=False):
        self.final_none = final_none

    def transcribe(self, seg):
        if seg.audio[0] == 1.0:
            if self.final_none:
                return None
            return Transcript("final", "en", seg.start, seg.end, seg.ended_at, seq=seg.seq)
        return Transcript(f"p{len(seg.audio) / 16000:.1f}", "en", seg.start, seg.end, seg.ended_at, seq=seg.seq)


class SlowSource(ListSource):
    """每塊之間停 50 ms，讓 asr 有空處理講到一半的音訊。"""

    def read(self, timeout):
        time.sleep(0.05)
        return super().read(timeout)


def run_partial(source, interval=1.0, final_at=7, final_none=False):
    events = []
    p = Pipeline(
        source, GrowingSegmenter(final_at), LenTranscriber(final_none), FakeTranslator(),
        on_line=lambda ln: events.append(("line", ln.seq, ln.source)),
        on_status=lambda s: None,
        on_partial=lambda seq, text: events.append(("partial", seq, text)),
        partial_interval=interval,
    )
    p.start()
    assert p.wait(5.0)
    return p, events


def test_partial_emitted_before_final_line():
    _, events = run_partial(SlowSource(numbered_chunks(8)))
    partials = [e for e in events if e[0] == "partial"]
    assert partials and all(e[1] == 1 for e in partials)
    line_at = events.index(("line", 1, "final"))
    assert all(events.index(e) < line_at for e in partials)


def test_no_partial_when_disabled():
    _, events = run_partial(SlowSource(numbered_chunks(8)), interval=None)
    assert [e for e in events if e[0] == "partial"] == []
    assert ("line", 1, "final") in events


def test_partial_interval_in_audio_time():
    _, events = run_partial(SlowSource(numbered_chunks(8)))
    assert [e[2] for e in events if e[0] == "partial"] == ["p1.0", "p2.0", "p3.0"]


def test_partial_does_not_count_as_skipped():
    p, _ = run_partial(ListSource(numbered_chunks(8)))
    assert p.status.skipped == 0


def test_partial_cleared_when_final_is_empty():
    _, events = run_partial(SlowSource(numbered_chunks(8)), final_none=True)
    assert events[-1] == ("partial", 1, "")


class DiscardingSegmenter(GrowingSegmenter):
    """講了一陣子之後切句器自己把這段丟掉（說話部分太短），沒有送出最終段。"""

    def feed(self, chunk):
        self.n += 1
        return []


def test_partial_cleared_when_segmenter_discards_sentence():
    events = []
    p = Pipeline(
        SlowSource(numbered_chunks(8)), DiscardingSegmenter(final_at=5), LenTranscriber(), FakeTranslator(),
        on_line=lambda ln: events.append(("line", ln.seq)), on_status=lambda s: None,
        on_partial=lambda seq, text: events.append(("partial", seq, text)), partial_interval=1.0,
    )
    p.start()
    assert p.wait(5.0)
    assert ("partial", 1, "p1.0") in events and events[-1] == ("partial", 1, "")
