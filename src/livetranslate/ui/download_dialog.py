"""第一次啟動時下載缺少的模型：進度條、取消、失敗可重試。"""
import threading
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from ..models import ModelSpec, default_download, ensure_model


class _Cancelled(Exception):
    pass


class _Signals(QObject):
    progress = Signal(int, int, str)  # done_mb, total_mb, 模型名
    finished = Signal(bool, str)  # 成功與否, 錯誤訊息


def _fmt_mb(n: int) -> int:
    return n // (1 << 20)


class DownloadDialog(QDialog):
    def __init__(self, specs: list[ModelSpec], dest: Path, download=default_download, parent=None) -> None:
        super().__init__(parent)
        self.specs = specs
        self.dest = dest
        self._download = download
        self._cancel = threading.Event()
        self._ok = False
        self._error = ""
        self._thread: threading.Thread | None = None
        self._sig = _Signals()
        self._sig.progress.connect(self._on_progress)
        self._sig.finished.connect(self._on_finished)

        total = sum(s.size or 0 for s in specs)
        self.setWindowTitle("下載模型")
        self.info = QLabel(
            f"第一次使用需要下載語音辨識與翻譯模型（約 {total / (1 << 30):.1f} GB），"
            "之後就能離線使用。"
        )
        self.info.setWordWrap(True)
        self.label = QLabel("準備下載…")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.retry_button = QPushButton("重試")
        self.retry_button.hide()
        self.retry_button.clicked.connect(self.start)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.clicked.connect(self._on_cancel)
        v = QVBoxLayout(self)
        v.addWidget(self.info)
        v.addWidget(self.label)
        v.addWidget(self.bar)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.retry_button)
        h.addWidget(self.cancel_button)
        v.addLayout(h)
        self.resize(480, 160)

    def error_text(self) -> str:
        return self._error

    def start(self) -> None:
        self._cancel.clear()
        self._error = ""
        self.retry_button.hide()
        self.label.setText("下載中…")
        self._thread = threading.Thread(target=self._work, daemon=True, name="model-download")
        self._thread.start()

    def _work(self) -> None:
        try:
            for spec in self.specs:
                def progress(done: int, total: int, name=spec.id) -> None:
                    if self._cancel.is_set():
                        raise _Cancelled()
                    self._sig.progress.emit(_fmt_mb(done), max(1, _fmt_mb(total)), name)

                ensure_model(spec, self.dest, progress, download=self._download)
            self._sig.finished.emit(True, "")
        except _Cancelled:
            self._sig.finished.emit(False, "已取消")
        except Exception as e:  # 網路、磁碟、雜湊不符…都讓使用者重試
            self._sig.finished.emit(False, str(e) or type(e).__name__)

    def _on_progress(self, done_mb: int, total_mb: int, name: str) -> None:
        self.bar.setValue(min(1000, done_mb * 1000 // total_mb))
        self.label.setText(f"{name}：{done_mb} / {total_mb} MB")

    def _on_finished(self, ok: bool, error: str) -> None:
        self._ok = ok
        if ok:
            self.bar.setValue(1000)
            self.accept()
            return
        self._error = error
        self.label.setText(f"下載失敗：{error}\n請確認網路後按「重試」。")
        self.retry_button.show()

    def _on_cancel(self) -> None:
        self._cancel.set()
        self.reject()

    def exec(self) -> int:
        self.start()
        return super().exec()

    def run_blocking(self) -> bool:
        """不顯示視窗，跑完下載後回傳是否成功（測試用，也可給命令列使用）。"""
        loop = QEventLoop()
        self._sig.finished.connect(lambda *_: loop.quit())
        self.start()
        loop.exec()
        return self._ok
