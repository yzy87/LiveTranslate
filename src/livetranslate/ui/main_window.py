"""主視窗：開始／停止、音源、翻譯設定、狀態與延遲、匯出、字幕外觀。

實際的模型與流程由 controller 提供（見 ui/app.py 的 Controller），
這裡只負責介面，方便用假的 controller 測試。
pipeline 的回呼來自其他執行緒，一律透過 Qt Signal 轉回介面執行緒。
"""
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig, save_config
from ..transcript import TranscriptLog
from ..types import PipelineStatus, SubtitleLine
from .overlay import SubtitleOverlay

DEFAULT_DEVICE = "預設播放裝置"


class Controller(Protocol):
    device_label: str
    model_label: str

    def output_devices(self) -> list[str]: ...
    def create_pipeline(self, audio_device: str | None, on_line, on_status, on_partial): ...
    def set_auto_language(self, enabled: bool) -> None: ...
    def set_translator(self, mode: str, url: str, model: str) -> None: ...
    def shutdown(self) -> None: ...


class _Bridge(QObject):
    line = Signal(object)
    status = Signal(object)
    partial = Signal(object)


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig, controller: Controller, config_path: Path) -> None:
        super().__init__()
        self.config = config
        self.controller = controller
        self.config_path = config_path
        self.transcript = TranscriptLog()
        self.pipeline = None
        self._ready = False
        self._gen = 0  # 每次開始 +1；舊流程晚到的狀態與字幕依編號丟掉
        self._time_offset = 0.0
        self._bridge = _Bridge()
        self._bridge.line.connect(self._on_line)
        self._bridge.status.connect(self._on_status)
        self._bridge.partial.connect(self._on_partial)

        self.overlay = SubtitleOverlay(on_geometry_changed=self._save_overlay_geometry)
        self.overlay.set_style(config.overlay_font_size, config.overlay_opacity)
        self.overlay.restore_geometry(config.overlay_geometry)

        self.setWindowTitle("LiveTranslate 即時翻譯字幕")
        self._build()
        self._set_running(False)

    # ---- 版面 ----
    def _build(self) -> None:
        root = QWidget()
        v = QVBoxLayout(root)

        top = QHBoxLayout()
        self.start_button = QPushButton("▶ 開始")
        self.stop_button = QPushButton("■ 停止")
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(self.stop)
        self.status_label = QLabel("準備中…")
        self.status_label.setWordWrap(True)
        top.addWidget(self.start_button)
        top.addWidget(self.stop_button)
        top.addWidget(self.status_label, 1)
        v.addLayout(top)

        form = QFormLayout()
        self.device_combo = QComboBox()
        self.device_combo.addItem(DEFAULT_DEVICE)
        for name in self.controller.output_devices():
            self.device_combo.addItem(name)
        if self.config.audio_device:
            i = self.device_combo.findText(self.config.audio_device)
            if i >= 0:
                self.device_combo.setCurrentIndex(i)
        form.addRow("音源：", self.device_combo)
        form.addRow("辨識模型：", QLabel(f"{self.controller.model_label}（{self.controller.device_label}）"))
        self.auto_language_check = QCheckBox("自動判斷語言（預設固定英文；非英文不保證品質）")
        self.auto_language_check.setChecked(self.config.auto_language)
        self.auto_language_check.toggled.connect(self._on_auto_language)
        form.addRow("", self.auto_language_check)
        v.addLayout(form)

        tbox = QGroupBox("翻譯")
        tl = QFormLayout(tbox)
        self.builtin_radio = QRadioButton("內建模型（離線）")
        self.external_radio = QRadioButton("外部伺服器（LM Studio、Ollama 等 OpenAI 相容 API）")
        group = QButtonGroup(self)
        group.addButton(self.builtin_radio)
        group.addButton(self.external_radio)
        (self.external_radio if self.config.translator_mode == "external" else self.builtin_radio).setChecked(True)
        self.url_edit = QLineEdit(self.config.external_url)
        self.model_edit = QLineEdit(self.config.external_model)
        self.model_edit.setPlaceholderText("模型名稱（LM Studio 可留空）")
        tl.addRow(self.builtin_radio)
        tl.addRow(self.external_radio)
        tl.addRow("網址：", self.url_edit)
        tl.addRow("模型：", self.model_edit)
        for w in (self.builtin_radio, self.external_radio):
            w.toggled.connect(self._on_translator_changed)
        self.url_edit.editingFinished.connect(self._on_translator_changed)
        self.model_edit.editingFinished.connect(self._on_translator_changed)
        v.addWidget(tbox)

        self.latency_label = QLabel("延遲：—　已略過：0 句")
        v.addWidget(self.latency_label)

        sbox = QGroupBox("字幕外觀")
        sl = QHBoxLayout(sbox)
        self.font_spin = QSpinBox()
        self.font_spin.setRange(12, 72)
        self.font_spin.setValue(self.config.overlay_font_size)
        self.font_spin.setSuffix(" px")
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(round(self.config.overlay_opacity * 100))
        self.font_spin.valueChanged.connect(self._on_style)
        self.opacity_slider.valueChanged.connect(self._on_style)
        self.overlay_toggle = QPushButton("顯示／隱藏字幕")
        self.overlay_toggle.clicked.connect(lambda: self.overlay.setVisible(not self.overlay.isVisible()))
        sl.addWidget(QLabel("字級"))
        sl.addWidget(self.font_spin)
        sl.addWidget(QLabel("背景不透明度"))
        sl.addWidget(self.opacity_slider, 1)
        sl.addWidget(self.overlay_toggle)
        v.addWidget(sbox)

        bottom = QHBoxLayout()
        self.export_button = QPushButton("匯出逐字稿…")
        self.export_button.clicked.connect(self._export_dialog)
        bottom.addWidget(QLabel("全程在本機處理，聲音與文字不會上傳。"))
        bottom.addStretch(1)
        bottom.addWidget(self.export_button)
        v.addLayout(bottom)

        self.setCentralWidget(root)
        self.resize(620, 420)

    # ---- 狀態 ----
    def set_ready(self, ready: bool, message: str) -> None:
        """controller 載入模型與翻譯引擎後呼叫。"""
        self._ready = ready
        self.status_label.setText(message)
        self._set_running(self.pipeline is not None)

    def _set_running(self, running: bool) -> None:
        self.start_button.setEnabled(self._ready and not running)
        self.stop_button.setEnabled(running)
        for w in (self.device_combo, self.builtin_radio, self.external_radio, self.url_edit, self.model_edit):
            w.setEnabled(not running)

    def start(self) -> None:
        if self.pipeline is not None or not self._ready:
            return
        self._on_translator_changed()
        device = self.device_combo.currentText()
        audio_device = None if device == DEFAULT_DEVICE else device
        self.config.audio_device = audio_device
        try:
            self._gen += 1
            gen = self._gen
            # 每次開始的時間從 0 算；接在上一段之後，匯出的 srt 時間軸才不會倒退
            self._time_offset = self.transcript.lines[-1].end if self.transcript.lines else 0.0
            self.pipeline = self.controller.create_pipeline(
                audio_device,
                lambda ln, g=gen: self._bridge.line.emit((g, ln)),
                lambda st, g=gen: self._bridge.status.emit((g, st)),
                lambda seq, text, g=gen: self._bridge.partial.emit((g, seq, text)),
            )
            self._set_running(True)
            self.overlay.clear()
            self.overlay.show()
            self.pipeline.start()
        except Exception as e:  # 開始失敗（例如音源打不開）：顯示原因，回到可開始狀態
            self.pipeline = None
            self._set_running(False)
            self.status_label.setText(f"無法開始：{e}")

    def stop(self) -> None:
        p, self.pipeline = self.pipeline, None
        if p is not None:
            self.status_label.setText("停止中…")
            p.stop()
            self._gen += 1  # 之後才送到的舊狀態一律忽略
            self.overlay.clear_partial()
            self.status_label.setText("已停止")
        self._set_running(False)

    def _on_line(self, payload) -> None:
        gen, line = payload
        if gen != self._gen:
            return
        if self._time_offset:
            line = replace(line, start=line.start + self._time_offset, end=line.end + self._time_offset)
        self.transcript.add(line)
        self.overlay.show_line(line)

    def _on_partial(self, payload) -> None:
        gen, seq, text = payload
        if gen == self._gen:
            self.overlay.show_partial(seq, text)

    def _on_status(self, payload) -> None:
        gen, st = payload
        if gen != self._gen:
            return
        if st.state == "running":
            text = "辨識中" + (f"　⚠ {st.message}" if st.message else "")
        elif st.state == "stopping":
            text = "停止中…"
        elif st.state == "error":
            text = f"錯誤：{st.message}"
            self.overlay.clear_partial()
            self.pipeline = None
            self._set_running(False)
        else:
            text = "已停止" + (f"　{st.message}" if st.message else "")
            if self.pipeline is not None and st.state == "idle":
                self.pipeline = None
                self._set_running(False)
        self.status_label.setText(text)
        if st.latencies:
            avg = sum(st.latencies) / len(st.latencies)
            lat = f"平均 {avg:.1f} 秒（最近 {len(st.latencies)} 句）"
        else:
            lat = "—"
        self.latency_label.setText(f"延遲：{lat}　已略過：{st.skipped} 句")

    # ---- 設定 ----
    def _on_auto_language(self, enabled: bool) -> None:
        self.config.auto_language = enabled
        self.controller.set_auto_language(enabled)

    def _on_translator_changed(self) -> None:
        self.config.translator_mode = "external" if self.external_radio.isChecked() else "builtin"
        self.config.external_url = self.url_edit.text().strip()
        self.config.external_model = self.model_edit.text().strip()
        self.controller.set_translator(
            self.config.translator_mode, self.config.external_url, self.config.external_model
        )

    def _on_style(self) -> None:
        self.config.overlay_font_size = self.font_spin.value()
        self.config.overlay_opacity = self.opacity_slider.value() / 100
        self.overlay.set_style(self.config.overlay_font_size, self.config.overlay_opacity)

    def _save_overlay_geometry(self, geom: list[int]) -> None:
        self.config.overlay_geometry = geom

    # ---- 匯出 ----
    def export_to(self, path: Path) -> None:
        self.transcript.save(path)

    def _export_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "匯出逐字稿", "逐字稿.srt", "字幕檔 (*.srt);;文字檔 (*.txt)"
        )
        if path:
            try:
                self.export_to(Path(path))
                self.status_label.setText(f"已匯出：{path}")
            except OSError as e:
                self.status_label.setText(f"匯出失敗：{e}")

    # ---- 關閉 ----
    def closeEvent(self, event) -> None:
        self.stop()
        g = self.overlay.geometry()
        self.config.overlay_geometry = [g.x(), g.y(), g.width(), g.height()]
        self.overlay.close()
        try:
            save_config(self.config, self.config_path)
        except OSError:
            pass
        self.controller.shutdown()
        super().closeEvent(event)
