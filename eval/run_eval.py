"""評測：辨識錯字率（WER）、翻譯品質（chrF）、端到端延遲。

用法（在專案根目錄）：
  uv run python -m eval.run_eval --device cuda --mt-gguf eval/data/models/X.gguf --name gpu-qwen3-4b
  uv run python -m eval.run_eval --device cpu  --mt-gguf eval/data/models/Y.gguf --name cpu-qwen2.5-1.5b

量的是什麼：
- WER：FLEURS 英文測試集抽 n 句，Whisper 辨識結果 vs. 標準英文（小寫去標點後比較）。
- chrF（端到端）：辨識結果 → 翻譯，vs. FLEURS 中文參考譯文（轉繁體）。
- chrF（只看翻譯）：標準英文 → 翻譯，vs. 同一份參考譯文；排除辨識錯誤的影響。
- 延遲：latency_n 句串成一段音檔（句間 1 秒靜音），照實際播放速度送進完整 pipeline，
  每句「VAD 判定說完 → 翻譯完成」的秒數。
翻譯評測時不帶前文（FLEURS 句子彼此無關）；延遲測試用產品實際設定（帶前 3 句）。
"""
import argparse
import csv
import datetime as dt
import json
import platform
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from eval.fleurs import load_fleurs_pairs
from eval.metrics import corpus_chrf, percentile, wer
from livetranslate.audio.source import WavFileSource
from livetranslate.llama_server import LlamaServer, find_llama_exe
from livetranslate.models import MODEL_REGISTRY, is_ready, model_path
from livetranslate.paths import models_dir
from livetranslate.pipeline import Pipeline
from livetranslate.postprocess import to_traditional
from livetranslate.segmenter import Segmenter, SileroVad
from livetranslate.transcriber import Transcriber
from livetranslate.translator import TranslationError, Translator
from livetranslate.types import Segment

RESULTS = Path(__file__).parent / "results"


def _machine() -> str:
    cpu = platform.processor()
    try:
        cpu = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip() or cpu
    except Exception:
        pass
    try:
        gpu = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception:
        gpu = "無"
    return f"CPU：{cpu}；GPU：{gpu or '無'}"


def _default_asr(device: str) -> str:
    spec = MODEL_REGISTRY["whisper-large-v3-turbo" if device == "cuda" else "whisper-small"]
    return str(model_path(spec, models_dir())) if is_ready(spec, models_dir()) else spec.id.removeprefix("whisper-")


def _translate_all(tr: Translator, texts: list[str]) -> tuple[list[str], list[float], int]:
    outs, times, fails = [], [], 0
    for text in texts:
        t = time.perf_counter()
        try:
            outs.append(to_traditional(tr.translate(text)) if text else "")
        except TranslationError:
            outs.append("")
            fails += 1
        times.append(time.perf_counter() - t)
    return outs, times, fails


def _latency_run(items, transcriber, url: str, partial_interval: float | None = None) -> tuple[list[float], int, int]:
    gap = np.zeros(16000, np.float32)
    parts = []
    for it in items:
        a, sr = sf.read(it.wav, dtype="float32")
        assert sr == 16000
        parts += [gap, a]
    parts.append(np.zeros(16000 * 2, np.float32))
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "latency.wav"
        sf.write(wav, np.concatenate(parts), 16000)
        lines = []
        pipe = Pipeline(
            WavFileSource(wav, realtime=True), Segmenter(SileroVad()), transcriber,
            Translator(url), lines.append, lambda s: None, max_pending=3,
            on_partial=lambda seq, text: None, partial_interval=partial_interval,
        )
        pipe.start()
        pipe.wait(len(items) * 30 + 60)
        skipped = pipe.status.skipped
        pipe.stop()
    return [ln.latency for ln in lines], len(lines), skipped


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--device", choices=["cpu", "cuda"], required=True)
    p.add_argument("--asr", help="Whisper 模型名稱或資料夾（預設依裝置）")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--mt-gguf", type=Path, help="用內附 llama-server 載入這個 GGUF")
    g.add_argument("--mt-url", help="現成的 OpenAI 相容 API")
    p.add_argument("--name", required=True, help="結果檔名，例如 gpu-qwen3-4b")
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--latency-n", type=int, default=30)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--human-check", type=int, default=0, help="另外輸出 N 句人工檢查表")
    p.add_argument("--skip-asr", action="store_true", help="只評翻譯（沿用同裝置先前的辨識結果）")
    p.add_argument("--partial", action="store_true", help="延遲測試時開啟邊講邊顯示英文（間隔與產品相同）")
    args = p.parse_args(argv)

    RESULTS.mkdir(parents=True, exist_ok=True)
    items = load_fleurs_pairs(args.n, args.seed)
    asr_name = args.asr or _default_asr(args.device)
    compute = "float16" if args.device == "cuda" else "int8"
    print(f"{len(items)} 句；辨識 {asr_name}（{args.device}）", flush=True)

    transcriber = Transcriber(asr_name, args.device, compute)
    asr_cache = RESULTS / f"asr-{args.device}-{Path(asr_name).name}.json"
    if args.skip_asr and asr_cache.exists():
        cached = json.loads(asr_cache.read_text(encoding="utf-8"))
        hyps, asr_times = cached["hyps"], cached["times"]
    else:
        hyps, asr_times = [], []
        for it in items:
            a, _ = sf.read(it.wav, dtype="float32")
            t = time.perf_counter()
            out = transcriber.transcribe(Segment(a, 0.0, len(a) / 16000, time.monotonic()))
            asr_times.append(time.perf_counter() - t)
            hyps.append(out.text if out else "")
        asr_cache.write_text(json.dumps({"hyps": hyps, "times": asr_times}, ensure_ascii=False), encoding="utf-8")
    w = wer([it.en for it in items], hyps)
    print(f"WER {w:.3f}", flush=True)

    server = None
    if args.mt_gguf:
        server = LlamaServer(
            find_llama_exe(args.device), args.mt_gguf,
            n_gpu_layers=99 if args.device == "cuda" else 0,
            log_path=Path(tempfile.gettempdir()) / f"eval-{args.name}-llama.log",
        )
        server.start()
        server.wait_ready(300)
        url, mt_label = server.base_url, args.mt_gguf.name
    else:
        url, mt_label = args.mt_url, args.mt_url
    try:
        tr = Translator(url, context_size=0, timeout=60)
        _translate_all(tr, ["Warm up."])  # 第一次推論較慢，不計入
        e2e, e2e_times, e2e_fail = _translate_all(tr, hyps)
        mt_only, mt_times, mt_fail = _translate_all(tr, [it.en for it in items])
        refs = [it.zh_ref for it in items]
        chrf_e2e, chrf_mt = corpus_chrf(e2e, refs), corpus_chrf(mt_only, refs)
        print(f"chrF 端到端 {chrf_e2e:.1f}，只看翻譯 {chrf_mt:.1f}", flush=True)
        partial = (1.0 if args.device == "cuda" else 2.0) if args.partial else None
        lat, n_lines, skipped = _latency_run(items[: args.latency_n], transcriber, url, partial)
    finally:
        if server:
            server.stop()

    lat_med = percentile(lat, 50) if lat else float("nan")
    lat_p90 = percentile(lat, 90) if lat else float("nan")
    print(f"延遲 中位數 {lat_med:.2f}s，P90 {lat_p90:.2f}s（{n_lines} 行，略過 {skipped}）", flush=True)

    summary = {
        "name": args.name, "date": dt.date.today().isoformat(), "machine": _machine(),
        "device": args.device, "asr": Path(asr_name).name, "mt": mt_label, "n": len(items),
        "wer": w, "chrf_e2e": chrf_e2e, "chrf_mt_only": chrf_mt,
        "asr_sec_mean": float(np.mean(asr_times)), "mt_sec_mean": float(np.mean(mt_times)),
        "mt_failures": e2e_fail + mt_fail,
        "latency_n": len(items[: args.latency_n]), "latency_lines": n_lines, "latency_skipped": skipped,
        "latency_median": lat_med, "latency_p90": lat_p90, "latency_max": max(lat) if lat else None,
    }
    (RESULTS / f"{args.name}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    rows = "\n".join(
        f"| {it.en} | {h} | {it.zh_ref} | {m} |" for it, h, m in list(zip(items, hyps, e2e))[:8]
    )
    md = f"""# 評測結果：{args.name}

- 日期：{summary['date']}
- 機器：{summary['machine']}
- 裝置：{args.device}；辨識：`{summary['asr']}`；翻譯：`{mt_label}`
- 資料：FLEURS 英文測試集隨機 {len(items)} 句（seed={args.seed}），中文參考譯文為 FLEURS `cmn_hans_cn` 轉繁體

| 指標 | 數值 | 說明 |
|---|---|---|
| 辨識錯字率 WER | {w:.1%} | 越低越好；數字寫法（100% vs one hundred percent）也算錯 |
| 翻譯 chrF（端到端） | {chrf_e2e:.1f} | 辨識結果再翻譯，對照參考譯文；0–100，越高越好 |
| 翻譯 chrF（只看翻譯） | {chrf_mt:.1f} | 用標準英文翻譯，排除辨識錯誤 |
| 每句辨識時間（平均） | {summary['asr_sec_mean']:.2f} 秒 | |
| 每句翻譯時間（平均） | {summary['mt_sec_mean']:.2f} 秒 | |
| 端到端延遲 中位數 / P90 | {lat_med:.2f} / {lat_p90:.2f} 秒 | {summary['latency_n']} 句照實際速度播放，從說完到字幕出現 |
| 翻譯失敗 | {summary['mt_failures']} 次 | |

## 範例（前 8 句）

| 英文原文 | 辨識結果 | 參考譯文 | 本程式譯文 |
|---|---|---|---|
{rows}
"""
    (RESULTS / f"{args.name}.md").write_text(md, encoding="utf-8")
    with open(RESULTS / f"{args.name}.jsonl", "w", encoding="utf-8") as f:
        for it, h, m, mo in zip(items, hyps, e2e, mt_only):
            f.write(json.dumps({"id": it.id, "en": it.en, "asr": h, "zh_ref": it.zh_ref,
                                "mt_e2e": m, "mt_only": mo}, ensure_ascii=False) + "\n")

    if args.human_check:
        with open(RESULTS / "human_check.csv", "w", encoding="utf-8-sig", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["編號", "英文原文", "辨識結果", "參考譯文", "本程式譯文", "正確(是/否)", "備註"])
            for i, (it, h, m) in enumerate(list(zip(items, hyps, e2e))[: args.human_check], 1):
                wr.writerow([i, it.en, h, it.zh_ref, m, "", ""])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
