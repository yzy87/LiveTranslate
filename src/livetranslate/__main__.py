"""入口：不帶參數開啟視窗；--wav / --loopback 走命令列。

範例：
  uv run python -m livetranslate --wav tests/fixtures/en_1.wav --translator-url http://127.0.0.1:8081/v1
  uv run python -m livetranslate --loopback --translator-url http://127.0.0.1:1234/v1
"""
import argparse
import logging
import signal
import sys
from pathlib import Path


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="livetranslate", description="即時英翻中字幕")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--wav", type=Path, help="改讀音檔（測試與示範用）")
    src.add_argument("--loopback", action="store_true", help="擷取電腦正在播放的聲音")
    p.add_argument("--realtime", action="store_true", help="--wav 時照實際播放速度送出")
    p.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    p.add_argument("--asr-model", help="覆寫 Whisper 模型（預設 GPU large-v3-turbo、CPU small）")
    p.add_argument("--auto-language", action="store_true", help="自動判斷語言（預設固定英文）")
    p.add_argument("--translator-url", help="OpenAI 相容 API，例如 http://127.0.0.1:1234/v1；沒給就只辨識")
    p.add_argument("--translator-model", default="")
    return p


def run_cli(args: argparse.Namespace) -> int:
    from .audio.loopback import LoopbackSource
    from .audio.source import WavFileSource
    from .config import AppConfig
    from .hardware import detect_device
    from .pipeline import Pipeline
    from .segmenter import Segmenter, SileroVad
    from .transcriber import Transcriber
    from .translator import Translator

    cfg = AppConfig()
    device = detect_device() if args.device == "auto" else args.device
    model = args.asr_model or (cfg.whisper_model_gpu if device == "cuda" else cfg.whisper_model_cpu)
    compute = "float16" if device == "cuda" else "int8"
    print(f"辨識模型：{model}（{device}），載入中…", flush=True)
    transcriber = Transcriber(model, device, compute, language=None if args.auto_language else "en")
    translator = Translator(args.translator_url, args.translator_model) if args.translator_url else None
    source = WavFileSource(args.wav, realtime=args.realtime) if args.wav else LoopbackSource()

    def on_line(line):
        tr = line.translation if line.translation is not None else ("（翻譯失敗）" if translator else "")
        print(f"[延遲 {line.latency:.1f}s] {line.source}\n{' ' * 12}{tr}", flush=True)

    last = {"msg": ""}

    def on_status(st):
        if st.message and st.message != last["msg"]:
            print(f"  ⚠ {st.message}", file=sys.stderr, flush=True)
        last["msg"] = st.message

    pipe = Pipeline(source, Segmenter(SileroVad()), transcriber, translator, on_line, on_status)
    print("開始（Ctrl+C 結束）", flush=True)
    pipe.start()
    try:
        while not pipe.wait(0.5):
            pass
    except KeyboardInterrupt:
        print("停止中…", flush=True)
    finally:
        pipe.stop()
    st = pipe.status
    if st.latencies:
        lat = sorted(st.latencies)
        print(f"最近 {len(lat)} 句延遲：中位數 {lat[len(lat) // 2]:.2f}s，最大 {lat[-1]:.2f}s；略過 {st.skipped} 句")
    return 1 if st.state == "error" else 0


def main(argv: list[str] | None = None) -> int:
    # Windows 主控台預設 cp950，印不出部分字元；統一改 UTF-8
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if hasattr(signal, "SIGBREAK"):  # Ctrl+Break 也當成 Ctrl+C，方便從其他程式要求結束
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    args = _build_parser().parse_args(argv)
    if args.wav or args.loopback:
        return run_cli(args)
    try:
        from .ui.app import run_gui
    except ImportError:
        print("圖形介面尚未完成，請先用 --wav 或 --loopback。")
        return 2
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
