"""GUI 煙霧測試：真模型、真 loopback。自動按開始、播放英文音檔、截圖、匯出、關閉。

用法：uv run python spikes/gui_smoke.py [秒數]
輸出：spikes/out/gui_main.png、gui_overlay.png、gui_transcript.srt、gui_smoke.txt
"""
import sys
import threading
import time
from pathlib import Path

import soundfile as sf
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from livetranslate.config import load_config
from livetranslate.hardware import detect_device
from livetranslate.paths import app_dir
from livetranslate.ui.app import Controller
from livetranslate.ui.main_window import MainWindow

OUT = Path("spikes/out")
SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 60


def play(seconds: float) -> None:
    import pyaudiowpatch as pa

    audio, sr = sf.read(OUT / "long.wav", dtype="float32")
    audio = audio[: int(sr * seconds)]
    p = pa.PyAudio()
    o = p.open(format=pa.paFloat32, channels=1, rate=sr, output=True)
    o.write(audio.tobytes())
    o.close()
    p.terminate()


def main() -> int:
    app = QApplication(sys.argv)
    cfg_path = app_dir() / "config.json"
    cfg = load_config(cfg_path)
    device = detect_device()
    ctl = Controller(cfg, device)
    win = MainWindow(cfg, ctl, cfg_path)
    ctl.ready.connect(win.set_ready)
    win.set_ready(False, "載入模型中…")
    win.show()
    t0 = time.monotonic()
    ctl.load_async()
    log = []
    state = {"phase": "loading"}

    def tick():
        if state["phase"] == "loading" and win.start_button.isEnabled():
            log.append(f"就緒 {time.monotonic() - t0:.1f}s：{win.status_label.text()}")
            win.start_button.click()
            state["phase"] = "running"
            state["t"] = time.monotonic()
            threading.Thread(target=play, args=(SECONDS,), daemon=True).start()
        elif state["phase"] == "running" and time.monotonic() - state["t"] > SECONDS + 4:
            win.grab().save(str(OUT / "gui_main.png"))
            win.overlay.grab().save(str(OUT / "gui_overlay.png"))
            win.export_to(OUT / "gui_transcript.srt")
            log.append(f"狀態：{win.status_label.text()}；{win.latency_label.text()}")
            log.append(f"字幕行數：{len(win.transcript.lines)}")
            win.close()
            state["phase"] = "done"
            app.quit()
        elif state["phase"] == "loading" and time.monotonic() - t0 > 240:
            log.append(f"逾時：{win.status_label.text()}")
            win.close()
            app.quit()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(200)
    app.exec()
    (OUT / "gui_smoke.txt").write_text("\n".join(log), encoding="utf-8")
    return 0 if state["phase"] == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
