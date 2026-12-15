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
    p.add_argument("--translator-url", help="改用外部 OpenAI 相容 API，例如 http://127.0.0.1:1234/v1（預設用內建翻譯引擎）")
    p.add_argument("--no-translate", action="store_true", help="只辨識，不翻譯")
    p.add_argument("--translator-model", default="")
    return p


def run_cli(args: argparse.Namespace) -> int:
    from .config import AppConfig
    from .hardware import detect_device
    from .transcriber import Transcriber
    from .translator import Translator

    from .models import ensure_model, model_path, models_for
    from .paths import logs_dir, models_dir

    cfg = AppConfig()
    device = detect_device() if args.device == "auto" else args.device
    whisper_spec, mt_spec = models_for(device)
    use_builtin = not args.translator_url and not args.no_translate
    needed = ([] if args.asr_model else [whisper_spec]) + ([mt_spec] if use_builtin else [])
    for spec in needed:
        ensure_model(spec, models_dir(), _console_progress(spec.id))
    model = args.asr_model or str(model_path(whisper_spec, models_dir()))
    compute = "float16" if device == "cuda" else "int8"
    print(f"辨識模型：{Path(model).name}（{device}），載入中…", flush=True)
    transcriber = Transcriber(model, device, compute, language=None if args.auto_language else "en")

    server = None
    if args.translator_url:
        translator = Translator(args.translator_url, args.translator_model)
    elif use_builtin:
        from .llama_server import LlamaServer, find_llama_exe

        exe = find_llama_exe(device)
        if exe is None:
            print("找不到內建翻譯引擎（llama-server.exe）；請用 --translator-url 或 --no-translate", file=sys.stderr)
            return 2
        print(f"翻譯模型：{mt_spec.filename}，啟動中…", flush=True)
        server = LlamaServer(exe, model_path(mt_spec, models_dir()),
                             n_gpu_layers=99 if device == "cuda" else 0,
                             log_path=logs_dir() / "llama-server-cli.log")
        try:
            server.start()
            server.wait_ready(180)
        except RuntimeError as e:
            server.stop()
            print(str(e), file=sys.stderr)
            return 1
        translator = Translator(server.base_url)
    else:
        translator = None
    try:
        return _run_pipeline(args, transcriber, translator)
    finally:
        if server is not None:
            server.stop()


def _console_progress(name: str):
    state = {"pct": -1}

    def progress(done: int, total: int) -> None:
        pct = done * 100 // max(total, 1)
        if pct >= state["pct"] + 5 or pct == 100 and state["pct"] != 100:
            state["pct"] = pct
            print(f"下載 {name}：{pct}%（{done >> 20} / {total >> 20} MB）", flush=True)

    return progress


def _run_pipeline(args, transcriber, translator) -> int:
    from .audio.loopback import LoopbackSource
    from .audio.source import WavFileSource
    from .pipeline import Pipeline
    from .segmenter import Segmenter, SileroVad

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
