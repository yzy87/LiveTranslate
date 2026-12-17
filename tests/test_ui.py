import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from livetranslate.config import AppConfig  # noqa: E402
from livetranslate.types import PipelineStatus, SubtitleLine  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def line(i, tr="譯"):
    return SubtitleLine(f"sentence {i}", None if tr is None else f"{tr}{i}", "en", i, i + 1, 0.5)


def flush(qapp):
    for _ in range(5):
        qapp.processEvents()


# ---- 字幕視窗 ----

def test_overlay_shows_latest_two_lines(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    for i in (1, 2, 3):
        ov.show_line(line(i))
    text = ov.plain_text()
    assert "sentence 1" not in text and "譯1" not in text
    assert "sentence 2" in text and "譯2" in text and "sentence 3" in text and "譯3" in text


def test_overlay_dims_previous_line(qapp):
    """使用者回報「慢一句」：兩句一樣亮時眼睛會先讀上面的舊句。新句要比舊句醒目。"""
    import re

    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_line(line(1))
    ov.show_line(line(2))
    html = ov._label.text()
    color = lambda word: re.search(r'color:(#[0-9a-f]{6})">' + word, html).group(1)  # noqa: E731
    assert color("譯1") != color("譯2") and color("sentence 1") != color("sentence 2")
    assert color("譯2") == "#ffe27a"  # 新句維持原本的亮黃


def test_overlay_failed_translation_text(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_line(line(1, tr=None))
    assert "（翻譯失敗）" in ov.plain_text()


def test_overlay_escapes_html(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_line(SubtitleLine("a <b>bold</b> & c", "<i>x</i>", "en", 0, 1, 0.1))
    assert "a <b>bold</b> & c" in ov.plain_text() and "<i>x</i>" in ov.plain_text()


def test_overlay_window_flags(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    flags = SubtitleOverlay().windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint and flags & Qt.WindowType.WindowStaysOnTopHint


# ---- 主視窗 ----

class FakePipeline:
    def __init__(self, on_line, on_status, on_partial=None):
        self.on_line, self.on_status, self.on_partial = on_line, on_status, on_partial
        self.started = self.stopped = False

    def start(self):
        self.started = True
        self.on_status(PipelineStatus("running"))

    def stop(self, timeout=5.0):
        self.stopped = True
        self.on_status(PipelineStatus("idle"))


class FakeController:
    device_label = "CPU"
    model_label = "small"

    def __init__(self):
        self.pipelines = []
        self.auto_language = None
        self.shutdown_called = False
        self.translator_settings = None

    def output_devices(self):
        return ["喇叭 A", "耳機 B"]

    def create_pipeline(self, audio_device, on_line, on_status, on_partial=None):
        p = FakePipeline(on_line, on_status, on_partial)
        self.pipelines.append((audio_device, p))
        return p

    def set_auto_language(self, enabled):
        self.auto_language = enabled

    def set_translator(self, mode, url, model):
        self.translator_settings = (mode, url, model)

    def shutdown(self):
        self.shutdown_called = True


@pytest.fixture
def window(qapp, tmp_path):
    from livetranslate.ui.main_window import MainWindow

    ctl = FakeController()
    w = MainWindow(AppConfig(), ctl, config_path=tmp_path / "config.json")
    w.set_ready(True, "就緒")
    yield w, ctl
    w.overlay.close()


def test_main_window_start_stop_with_fakes(qapp, window):
    w, ctl = window
    w.start_button.click()
    flush(qapp)
    assert ctl.pipelines and ctl.pipelines[0][1].started
    assert "辨識中" in w.status_label.text()
    assert w.overlay.isVisible()
    w.stop_button.click()
    flush(qapp)
    assert ctl.pipelines[0][1].stopped
    assert "已停止" in w.status_label.text()


def test_start_disabled_until_ready(qapp, tmp_path):
    from livetranslate.ui.main_window import MainWindow

    w = MainWindow(AppConfig(), FakeController(), config_path=tmp_path / "c.json")
    assert not w.start_button.isEnabled()
    w.set_ready(True, "就緒")
    assert w.start_button.isEnabled()
    w.overlay.close()


def test_lines_from_worker_thread_reach_overlay_and_transcript(qapp, window):
    import threading

    w, ctl = window
    w.start_button.click()
    pipe = ctl.pipelines[0][1]
    t = threading.Thread(target=lambda: pipe.on_line(line(7)))
    t.start()
    t.join()
    flush(qapp)
    assert "譯7" in w.overlay.plain_text()
    assert w.transcript.lines[-1].source == "sentence 7"


def test_error_status_shows_message_and_resets_buttons(qapp, window):
    w, ctl = window
    w.start_button.click()
    ctl.pipelines[0][1].on_status(PipelineStatus("error", message="找不到播放裝置，請重新選擇音源"))
    flush(qapp)
    assert "找不到播放裝置" in w.status_label.text()
    assert w.start_button.isEnabled() and not w.stop_button.isEnabled()


def test_latency_and_skipped_display(qapp, window):
    w, ctl = window
    w.start_button.click()
    ctl.pipelines[0][1].on_status(PipelineStatus("running", skipped=2, latencies=[1.0, 2.0]))
    flush(qapp)
    assert "1.5" in w.latency_label.text() and "2" in w.latency_label.text()


def test_selected_audio_device_passed(qapp, window):
    w, ctl = window
    w.device_combo.setCurrentText("耳機 B")
    w.start_button.click()
    assert ctl.pipelines[0][0] == "耳機 B"


def test_auto_language_checkbox(qapp, window):
    w, ctl = window
    w.auto_language_check.setChecked(True)
    assert ctl.auto_language is True and w.config.auto_language is True


def test_close_saves_config_and_shuts_down(qapp, window, tmp_path):
    from livetranslate.config import load_config

    w, ctl = window
    w.font_spin.setValue(36)
    w.close()
    flush(qapp)
    assert ctl.shutdown_called
    assert load_config(tmp_path / "config.json").overlay_font_size == 36


def test_export_writes_srt(qapp, window, tmp_path):
    w, _ = window
    w.transcript.add(line(1))
    w.export_to(tmp_path / "out.srt")
    assert "sentence 1" in (tmp_path / "out.srt").read_text(encoding="utf-8-sig")


# ---- 下載對話框 ----

def test_download_dialog_success(qapp, tmp_path):
    from livetranslate.models import ModelSpec
    from livetranslate.ui.download_dialog import DownloadDialog

    spec = ModelSpec("m", "gguf", "o/r", "m.gguf", 4, None)

    def fake_download(url, part, progress):
        part.write_bytes(b"abcd")
        progress(4, 4)

    dlg = DownloadDialog([spec], tmp_path, download=fake_download)
    assert dlg.run_blocking() is True
    assert (tmp_path / "m.gguf").read_bytes() == b"abcd"


def test_download_dialog_failure_reports_error(qapp, tmp_path):
    from livetranslate.models import ModelSpec
    from livetranslate.ui.download_dialog import DownloadDialog

    spec = ModelSpec("m", "gguf", "o/r", "m.gguf", 4, None)

    def failing(url, part, progress):
        raise OSError("網路中斷")

    dlg = DownloadDialog([spec], tmp_path, download=failing)
    assert dlg.run_blocking() is False
    assert "網路中斷" in dlg.error_text()
    assert not dlg.retry_button.isHidden()  # 失敗後出現「重試」


def test_overlay_grows_to_fit_long_lines_keeping_bottom(qapp):
    """長句不能被截掉；長高時下緣位置不變（字幕通常放在畫面下方）。"""
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show()
    ov.setGeometry(100, 500, 800, 180)
    flush(qapp)
    bottom = ov.geometry().bottom()
    long_en = "All nouns alongside the words say for you always begin with a capital letter, " * 2
    long_zh = "所有與相關的名詞，即使出現在句子中間，也必須以大寫字母開頭。" * 3
    for i in range(2):
        ov.show_line(SubtitleLine(long_en, long_zh, "en", i, i + 1, 0.1))
    flush(qapp)
    label = ov._label
    assert label.height() >= label.heightForWidth(label.width())
    assert ov.geometry().bottom() == bottom


def test_stale_status_from_previous_run_is_ignored(qapp, window):
    """舊流程停止後才送來的 idle／error 狀態與字幕，不能影響新開始的流程。"""
    w, ctl = window
    w.start_button.click()
    w.stop_button.click()
    w.start_button.click()
    flush(qapp)
    old, new = ctl.pipelines[0][1], ctl.pipelines[1][1]
    old.on_status(PipelineStatus("idle", message="翻譯失敗：逾時"))
    old.on_status(PipelineStatus("error", message="發生錯誤"))
    old.on_line(line(9))
    flush(qapp)
    assert w.stop_button.isEnabled() and not w.start_button.isEnabled()
    assert "譯9" not in w.overlay.plain_text()
    w.stop_button.click()
    flush(qapp)
    assert new.stopped


class _FakeTranscriber:
    def __init__(self, language):
        self.language = language


def _controller(device, factory, config=None):
    from livetranslate.ui.app import Controller

    ctl = Controller(config or AppConfig(), device, transcriber_factory=factory)
    ctl._start_server = lambda: "就緒"  # 不啟動真的翻譯引擎
    got = []
    ctl.ready.connect(lambda ok, msg: got.append((ok, msg)))
    return ctl, got


def test_controller_falls_back_to_cpu_when_gpu_load_fails(qapp):
    """顯示卡記憶體不足或缺 DLL 時，改用 CPU，不能讓程式整個不能用。"""
    calls = []

    def factory(path, device, compute, language):
        calls.append((device, compute))
        if device == "cuda":
            raise RuntimeError("CUDA failed with error out of memory")
        return _FakeTranscriber(language)

    ctl, got = _controller("cuda", factory)
    ctl._load()
    assert calls == [("cuda", "float16"), ("cpu", "int8")]
    assert got[-1][0] is True and "CPU" in got[-1][1]
    assert ctl.transcriber is not None


def test_controller_cpu_load_failure_reports_error(qapp):
    def factory(path, device, compute, language):
        raise RuntimeError("模型檔損壞")

    ctl, got = _controller("cpu", factory)
    ctl._load()
    assert got[-1][0] is False and "模型檔損壞" in got[-1][1]


def test_auto_language_toggled_during_load_is_applied(qapp):
    cfg = AppConfig(auto_language=False)

    def factory(path, device, compute, language):
        ctl.set_auto_language(True)  # 使用者在載入期間勾選
        cfg.auto_language = True
        return _FakeTranscriber(language)

    ctl, _ = _controller("cpu", factory, cfg)
    ctl._load()
    assert ctl.transcriber.language is None  # None = 自動判斷


def test_transcript_time_continues_across_restarts(qapp, window):
    """停止再開始後，每段的時間從 0 重算；匯出的 srt 時間軸不能倒退。"""
    w, ctl = window
    w.start_button.click()
    ctl.pipelines[0][1].on_line(SubtitleLine("first", "一", "en", 100.0, 102.0, 0.1))
    flush(qapp)
    w.stop_button.click()
    w.start_button.click()
    ctl.pipelines[1][1].on_line(SubtitleLine("second", "二", "en", 1.0, 3.0, 0.1))
    flush(qapp)
    starts = [ln.start for ln in w.transcript.lines]
    assert starts == sorted(starts) and w.transcript.lines[1].start >= 102.0


# ---- 邊講邊顯示英文 ----

def sline(i):
    return SubtitleLine(f"sentence {i}", f"譯{i}", "en", i, i + 1, 0.5, seq=i)


def test_overlay_partial_shown_below_latest_line(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_line(sline(1))
    ov.show_line(sline(2))
    ov.show_partial(3, "hello wor")
    text = ov.plain_text()
    assert "sentence 2" in text and "hello wor…" in text and "sentence 1" not in text
    assert text.index("sentence 2") < text.index("hello wor")
    assert re.search(r'font-style:italic[^>]*>hello wor', ov._label.text())


def test_overlay_final_line_clears_partial(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_line(sline(2))
    ov.show_partial(3, "x")
    ov.show_line(sline(3))
    text = ov.plain_text()
    assert "x…" not in text and "sentence 2" in text and "sentence 3" in text


def test_overlay_ignores_stale_partial(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_line(sline(3))
    ov.show_partial(3, "old")
    assert "old" not in ov.plain_text()


def test_overlay_empty_partial_clears(qapp):
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.show_partial(3, "x")
    ov.show_partial(3, "")
    assert "x…" not in ov.plain_text()


def test_partial_from_worker_reaches_overlay(qapp, window):
    import threading

    w, ctl = window
    w.start_button.click()
    t = threading.Thread(target=ctl.pipelines[0][1].on_partial, args=(1, "hi"))
    t.start()
    t.join()
    flush(qapp)
    assert "hi…" in w.overlay.plain_text()


def test_partial_from_old_pipeline_ignored(qapp, window):
    w, ctl = window
    w.start_button.click()
    w.stop_button.click()
    w.start_button.click()
    ctl.pipelines[0][1].on_partial(1, "old")
    flush(qapp)
    assert "old" not in w.overlay.plain_text()


@pytest.mark.parametrize("device,fail_gpu,expected", [("cuda", False, 1.0), ("cpu", False, 2.0), ("cuda", True, None)])
def test_partial_disabled_after_gpu_fallback(qapp, device, fail_gpu, expected):
    """GPU 失敗改用 CPU 跑 turbo 時一段要好幾秒，邊講邊辨識會拖慢最終字幕，要關掉。"""
    def factory(path, dev, compute, language):
        if dev == "cuda" and fail_gpu:
            raise RuntimeError("CUDA failed")
        return _FakeTranscriber(language)

    ctl, _ = _controller(device, factory)
    ctl._load()
    assert ctl.partial_interval == expected


@pytest.mark.parametrize("how", ["stop", "error"])
def test_partial_cleared_on_stop_or_error(qapp, window, how):
    """停止或出錯後不會再有完整字幕來取代，講到一半的英文要清掉，不然看起來像還在辨識。"""
    w, ctl = window
    w.start_button.click()
    p = ctl.pipelines[0][1]
    p.on_partial(1, "hi")
    flush(qapp)
    if how == "stop":
        w.stop_button.click()
    else:
        p.on_status(PipelineStatus("error", message="找不到播放裝置"))
    flush(qapp)
    assert "hi…" not in w.overlay.plain_text()


def test_overlay_bottom_stays_fixed_when_content_shrinks(qapp):
    """使用者回報字幕一直往下跑、跑到另一個螢幕：內容變短時位置往下移、高度卻沒縮。"""
    from livetranslate.ui.overlay import SubtitleOverlay

    ov = SubtitleOverlay()
    ov.set_style(24, 0.75)
    ov.setGeometry(528, -300, 1000, 140)
    ov.show()
    flush(qapp)
    long = "because driver behavior cannot be predicted with one hundred percent certainty and so on " * 2
    bottoms = []
    for i in range(1, 5):
        ov.show_line(sline(2 * i))
        flush(qapp)
        bottoms.append(ov.geometry().bottom())
        ov.show_partial(2 * i + 1, long if i % 2 else "hello")
        flush(qapp)
        bottoms.append(ov.geometry().bottom())
    ov.close()
    assert len(set(bottoms)) == 1, bottoms
