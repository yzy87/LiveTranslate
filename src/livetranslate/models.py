"""第一次啟動時下載模型；下載到 .part，驗證大小與雜湊後才改成正式檔名。

progress(done, total) 回呼可以拋出例外來取消下載（例如使用者按「取消」）。
"""
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

import httpx

Progress = Callable[[int, int], None]
Download = Callable[[str, Path, Progress], None]

_HF = "https://huggingface.co"


@dataclass(frozen=True)
class ModelSpec:
    id: str
    kind: Literal["whisper", "gguf"]
    repo: str
    filename: str | None  # gguf 的檔名；whisper 為 None
    size: int | None  # gguf 檔，或 whisper 的 model.bin 大小
    sha256: str | None
    revision: str = "main"
    files: tuple[str, ...] = field(default=())  # whisper 要下載的檔案
    license: str = ""

    def url(self, name: str) -> str:
        return f"{_HF}/{self.repo}/resolve/{self.revision}/{name}"


MODEL_REGISTRY: dict[str, ModelSpec] = {
    "whisper-small": ModelSpec(
        id="whisper-small", kind="whisper", repo="Systran/faster-whisper-small", filename=None,
        size=483546902, sha256="3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
        revision="536b0662742c02347bc0e980a01041f333bce120",
        files=("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"), license="MIT",
    ),
    "whisper-large-v3-turbo": ModelSpec(
        id="whisper-large-v3-turbo", kind="whisper", repo="dropbox-dash/faster-whisper-large-v3-turbo",
        filename=None, size=1617884929,
        sha256="e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da",
        revision="0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
        files=("config.json", "model.bin", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"),
        license="MIT",
    ),
    # 依 eval/results/README.md 的評測選定（2026-12-15）
    "mt-gpu": ModelSpec(
        id="mt-gpu", kind="gguf", repo="unsloth/Qwen3-4B-Instruct-2507-GGUF",
        filename="Qwen3-4B-Instruct-2507-Q4_K_M.gguf", size=2497281120,
        sha256="3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597",
        revision="a06e946bb6b655725eafa393f4a9745d460374c9", license="Apache-2.0",
    ),
    "mt-cpu": ModelSpec(
        id="mt-cpu", kind="gguf", repo="Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        filename="qwen2.5-1.5b-instruct-q4_k_m.gguf", size=1117320736,
        sha256="6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
        revision="91cad51170dc346986eccefdc2dd33a9da36ead9", license="Apache-2.0",
    ),
}


def models_for(device: str) -> list[ModelSpec]:
    if device == "cuda":
        return [MODEL_REGISTRY["whisper-large-v3-turbo"], MODEL_REGISTRY["mt-gpu"]]
    return [MODEL_REGISTRY["whisper-small"], MODEL_REGISTRY["mt-cpu"]]


def model_path(spec: ModelSpec, dest: Path) -> Path:
    """gguf：模型檔；whisper：放檔案的資料夾（可直接給 WhisperModel）。"""
    return dest / spec.filename if spec.kind == "gguf" else dest / spec.id


def is_ready(spec: ModelSpec, dest: Path) -> bool:
    if spec.kind == "gguf":
        p = model_path(spec, dest)
        return p.is_file() and (spec.size is None or p.stat().st_size == spec.size)
    d = model_path(spec, dest)
    for name in spec.files:
        p = d / name
        if not p.is_file() or p.stat().st_size == 0:
            return False
    return spec.size is None or (d / "model.bin").stat().st_size == spec.size


def default_download(url: str, part_path: Path, progress: Progress) -> None:
    """串流下載到 part_path；已有部分檔案時用 Range 續傳。"""
    start = part_path.stat().st_size if part_path.exists() else 0
    headers = {"Range": f"bytes={start}-"} if start else {}
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0, read=60.0)) as client:
        with client.stream("GET", url, headers=headers) as r:
            if r.status_code == 416:  # 已經下載完整
                return
            r.raise_for_status()
            if r.status_code != 206:  # 伺服器不支援續傳，從頭來
                start = 0
            total = start + int(r.headers.get("content-length", 0))
            done = start
            with open(part_path, "ab" if start else "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    done += len(chunk)
                    progress(done, total)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def _fetch(url: str, final: Path, size: int | None, sha256: str | None,
           progress: Progress, download: Download) -> None:
    final.parent.mkdir(parents=True, exist_ok=True)
    part = final.with_name(final.name + ".part")
    if part.exists() and size is not None and part.stat().st_size > size:
        part.unlink()
    download(url, part, progress)
    if size is not None and part.stat().st_size != size:
        got = part.stat().st_size
        part.unlink()
        raise ValueError(f"{final.name} 大小不符（{got} ≠ {size}），請重新下載")
    if sha256 is not None and _sha256(part) != sha256:
        part.unlink()
        raise ValueError(f"{final.name} 內容檢查失敗，檔案可能損壞，請重新下載")
    os.replace(part, final)


def ensure_model(spec: ModelSpec, dest: Path, progress: Progress,
                 download: Download = default_download) -> Path:
    target = model_path(spec, dest)
    if is_ready(spec, dest):
        return target
    if spec.kind == "gguf":
        if target.exists():
            target.unlink()
        _fetch(spec.url(spec.filename), target, spec.size, spec.sha256, progress, download)
        return target

    total = (spec.size or 0) + 5_000_000  # model.bin 以外的檔案約數 MB
    base = 0
    for name in spec.files:
        final = target / name
        is_bin = name == "model.bin"

        def sub(done: int, _total: int, base=base) -> None:
            progress(min(base + done, total), total)

        if not (final.is_file() and (not is_bin or spec.size is None or final.stat().st_size == spec.size)):
            _fetch(spec.url(name), final, spec.size if is_bin else None,
                   spec.sha256 if is_bin else None, sub, download)
        base += final.stat().st_size
    progress(total, total)
    return target
