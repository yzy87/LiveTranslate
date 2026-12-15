"""從 FLEURS 英文測試集挑 3 段 5–10 秒的音檔當測試 fixture（一次性腳本）。

用法：uv run python spikes/make_fixtures.py eval/data/fleurs tests/fixtures
"""
import csv
import json
import sys
import tarfile
from pathlib import Path

import opencc


def read_tsv(path: Path) -> list[list[str]]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def main(data_dir: Path, out_dir: Path) -> None:
    en = read_tsv(data_dir / "en_test.tsv")
    zh = {row[0]: row[2] for row in read_tsv(data_dir / "zh_test.tsv")}
    conv = opencc.OpenCC("s2twp")
    picks, seen = [], set()
    for row in en:
        sid, wav, text, n = row[0], row[1], row[2], int(row[5])
        if sid in zh and sid not in seen and 80000 <= n <= 160000:
            picks.append((sid, wav, text, conv.convert(zh[sid])))
            seen.add(sid)
        if len(picks) == 3:
            break
    out_dir.mkdir(parents=True, exist_ok=True)
    expected = {}
    names = {p[1]: f"en_{i + 1}" for i, p in enumerate(picks)}
    with tarfile.open(data_dir / "en_test.tar.gz") as tar:
        for m in tar:
            base = Path(m.name).name
            if base in names and m.isfile():
                (out_dir / f"{names[base]}.wav").write_bytes(tar.extractfile(m).read())
    for i, (sid, wav, text, zh_text) in enumerate(picks):
        expected[f"en_{i + 1}"] = {"fleurs_id": sid, "en": text, "zh": zh_text}
    (out_dir / "expected.json").write_text(
        json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(expected, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
