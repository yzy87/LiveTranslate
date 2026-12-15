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
