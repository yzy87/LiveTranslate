"""圖形介面入口：決定裝置 → 下載缺少的模型 → 背景載入辨識模型與翻譯引擎 → 主視窗。"""
import logging
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QMessageBox

from ..config import AppConfig, load_config
from ..hardware import detect_device
from ..llama_server import find_llama_exe
from ..models import MODEL_REGISTRY, model_path, models_for
from ..paths import app_dir, logs_dir, models_dir

log = logging.getLogger(__name__)




def _default_transcriber(path: str, device: str, compute: str, language):
    from ..transcriber import Transcriber

    return Transcriber(path, device, compute, language=language)


class Controller(QObject):
    """持有辨識模型與翻譯引擎，替主視窗建立 pipeline。"""

    ready = Signal(bool, str)

    def __init__(self, config: AppConfig, device: str, transcriber_factory=None) -> None:
        super().__init__()
        self._transcriber_factory = transcriber_factory or _default_transcriber
        self.config = config
        self.device = device
        self.device_label = "GPU" if device == "cuda" else "CPU"
        whisper_id = "whisper-large-v3-turbo" if device == "cuda" else "whisper-small"
        self.whisper_spec = MODEL_REGISTRY[whisper_id]
        self.mt_spec = MODEL_REGISTRY["mt-gpu" if device == "cuda" else "mt-cpu"]
        self.model_label = whisper_id.removeprefix("whisper-")
        self.transcriber = None
        self.server = None
        # 邊講邊顯示英文的更新間隔（秒）；None = 關閉。實測辨識一段：GPU 0.2 秒、CPU 1 秒
        self.partial_interval: float | None = None
        self._mode = config.translator_mode
        self._url = config.external_url
        self._model = config.external_model
        self._lock = threading.Lock()

    # ---- 載入 ----
    def load_async(self) -> None:
        threading.Thread(target=self._load, daemon=True, name="model-load").start()

    def _load(self) -> None:
        path = str(model_path(self.whisper_spec, models_dir()))
        language = None if self.config.auto_language else "en"
        note = ""
        try:
            compute = "float16" if self.device == "cuda" else "int8"
            transcriber = self._transcriber_factory(path, self.device, compute, language)
        except Exception as e:
            if self.device != "cuda":
                log.exception("載入辨識模型失敗")
                self.ready.emit(False, f"載入辨識模型失敗：{e}")
                return
            # 顯示卡記憶體不足、缺 DLL 等：改用 CPU（同一個模型，較慢）
            log.exception("顯示卡無法載入辨識模型，改用 CPU")
            try:
                transcriber = self._transcriber_factory(path, "cpu", "int8", language)
            except Exception as e2:
                log.exception("CPU 也無法載入辨識模型")
                self.ready.emit(False, f"載入辨識模型失敗：{e2}")
                return
            note = f"；顯示卡無法使用（{str(e).splitlines()[0][:60]}），辨識已改用 CPU，速度較慢"
            # CPU 跑 turbo 一段要好幾秒，邊講邊辨識會拖慢最終字幕，所以關掉
            self.partial_interval = None
        else:
            self.partial_interval = 1.0 if self.device == "cuda" else 2.0
        # 載入期間使用者可能切換了「自動判斷語言」，以最新設定為準
        transcriber.language = None if self.config.auto_language else "en"
        self.transcriber = transcriber
        msg = self._start_server()
        self.ready.emit(True, msg + note)

    def _start_server(self) -> str:
        exe = find_llama_exe(self.device)
        if exe is None:
            return "就緒（找不到內建翻譯引擎，請改用外部伺服器）"
        try:
            try:
                srv = self._launch_server(exe, 99 if self.device == "cuda" else 0)
            except RuntimeError:
                if self.device != "cuda":
                    raise
                log.exception("翻譯引擎無法在顯示卡上啟動，改用 CPU")
                srv = self._launch_server(exe, 0)
            with self._lock:
                self.server = srv
            return f"就緒（{self.device_label}）"
        except Exception as e:
            log.exception("翻譯引擎啟動失敗")
            return f"就緒，但內建翻譯引擎啟動失敗：{str(e).splitlines()[0]}（可改用外部伺服器）"

    def _launch_server(self, exe: Path, n_gpu_layers: int):
        from ..llama_server import LlamaServer

        srv = LlamaServer(exe, model_path(self.mt_spec, models_dir()), n_gpu_layers=n_gpu_layers,
                          log_path=logs_dir() / "llama-server.log")
        srv.start()
        try:
            srv.wait_ready(180)
        except RuntimeError:
            srv.stop()
            raise
        return srv

    # ---- 給主視窗用 ----
    def output_devices(self) -> list[str]:
        try:
            from ..audio.loopback import list_output_devices

            return list_output_devices()
        except Exception:
            log.exception("列出播放裝置失敗")
            return []

    def set_auto_language(self, enabled: bool) -> None:
        if self.transcriber is not None:
            self.transcriber.language = None if enabled else "en"

    def set_translator(self, mode: str, url: str, model: str) -> None:
        self._mode, self._url, self._model = mode, url, model

    def _make_translator(self):
        from ..translator import Translator

        if self._mode == "external":
            if not self._url:
                raise RuntimeError("請填寫外部翻譯伺服器的網址")
            return Translator(self._url, self._model)
        with self._lock:
            srv = self.server
        if srv is None:
            raise RuntimeError("內建翻譯引擎沒有啟動，請改用外部伺服器")
        return Translator(srv.base_url)

    def create_pipeline(self, audio_device, on_line, on_status, on_partial=None):
        from ..audio.loopback import LoopbackSource
        from ..pipeline import Pipeline
        from ..segmenter import Segmenter, SileroVad

        if self.transcriber is None:
            raise RuntimeError("辨識模型尚未載入")
        return Pipeline(
            LoopbackSource(audio_device), Segmenter(SileroVad()), self.transcriber,
            self._make_translator(), on_line, on_status,
            on_partial=on_partial, partial_interval=self.partial_interval,
        )

    def shutdown(self) -> None:
        with self._lock:
            srv, self.server = self.server, None
        if srv is not None:
            srv.stop()


def _ensure_models(device: str) -> bool:
    from ..models import is_ready
    from .download_dialog import DownloadDialog

    dest = models_dir()
    missing = [s for s in models_for(device) if not is_ready(s, dest)]
    if not missing:
        return True
    # 失敗時對話框內有「重試」；使用者按取消或關掉就結束
    return DownloadDialog(missing, dest).exec() == DownloadDialog.DialogCode.Accepted


def run_gui() -> int:
    from .main_window import MainWindow

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(logs_dir() / "livetranslate.log", encoding="utf-8")],
        force=True,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 健康檢查每 0.25 秒一次，不寫進日誌
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("LiveTranslate")
    config_path = app_dir() / "config.json"
    config = load_config(config_path)
    device = detect_device() if config.device == "auto" else config.device
    log.info("使用裝置：%s", device)

    if not _ensure_models(device):
        QMessageBox.warning(None, "LiveTranslate", "沒有模型無法使用，下次開啟時會再嘗試下載。")
        return 1

    controller = Controller(config, device)
    window = MainWindow(config, controller, config_path)
    controller.ready.connect(window.set_ready)
    window.set_ready(False, "載入模型中…（第一次使用顯示卡時約需 15 秒）")
    window.show()
    controller.load_async()
    return app.exec()
