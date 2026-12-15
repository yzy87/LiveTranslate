"""FLEURS（Google，CC BY 4.0）英文語音與中文參考譯文配對。

英文測試集每句可能有多個錄音，只取第一個；中文參考譯文用同一個句子 id 對應，轉成繁體。
資料下載到 eval/data/fleurs/（不進 git）。
"""
import csv
import random
import tarfile
from dataclasses import dataclass
from pathlib import Path

import httpx

DATA = Path(__file__).parent / "data" / "fleurs"
_BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data"
_FILES = {
    "en_test.tsv": "en_us/test.tsv",
    "zh_test.tsv": "cmn_hans_cn/test.tsv",
    "en_test.tar.gz": "en_us/audio/test.tar.gz",
}


@dataclass(frozen=True)
class EvalItem:
    id: str
    wav: Path
    en: str
    zh_ref: str


def _read_tsv(path: Path) -> list[list[str]]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def pair_rows(en_rows: list[list[str]], zh_rows: list[list[str]]) -> list[tuple[str, str, str, str]]:
    """回傳 (id, 英文音檔名, 英文原文, 中文譯文)，依英文檔順序，每個 id 一筆。"""
    zh = {}
    for row in zh_rows:
        zh.setdefault(row[0], row[2])
    out, seen = [], set()
    for row in en_rows:
        sid = row[0]
        if sid in zh and sid not in seen:
            seen.add(sid)
            out.append((sid, row[1], row[2], zh[sid]))
    return out


def ensure_data(data: Path = DATA) -> None:
    data.mkdir(parents=True, exist_ok=True)
    for name, remote in _FILES.items():
        target = data / name
        if target.exists():
            continue
        part = target.with_suffix(target.suffix + ".part")
        with httpx.stream("GET", f"{_BASE}/{remote}", follow_redirects=True, timeout=60) as r:
            r.raise_for_status()
            with open(part, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
        part.replace(target)


def load_fleurs_pairs(n: int, seed: int = 0, data: Path = DATA) -> list[EvalItem]:
    from livetranslate.postprocess import to_traditional

    ensure_data(data)
    pairs = pair_rows(_read_tsv(data / "en_test.tsv"), _read_tsv(data / "zh_test.tsv"))
    chosen = random.Random(seed).sample(pairs, min(n, len(pairs)))
    wav_dir = data / "wav"
    wav_dir.mkdir(exist_ok=True)
    need = {wav for _, wav, _, _ in chosen if not (wav_dir / wav).exists()}
    if need:
        with tarfile.open(data / "en_test.tar.gz") as tar:
            for m in tar:
                name = Path(m.name).name
                if name in need and m.isfile():
                    (wav_dir / name).write_bytes(tar.extractfile(m).read())
    return [EvalItem(sid, wav_dir / wav, en, to_traditional(zh)) for sid, wav, en, zh in chosen]
