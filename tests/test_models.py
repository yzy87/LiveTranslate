import hashlib
from dataclasses import replace

import pytest

from livetranslate.models import MODEL_REGISTRY, ModelSpec, ensure_model, is_ready, models_for

CONTENT = b"fake-gguf-content" * 100
SPEC = ModelSpec(
    id="mt-test", kind="gguf", repo="owner/repo", filename="m.gguf",
    size=len(CONTENT), sha256=hashlib.sha256(CONTENT).hexdigest(),
)


class FakeDownload:
    def __init__(self, content=CONTENT, fail=False):
        self.content, self.fail, self.calls = content, fail, 0

    def __call__(self, spec, part_path, progress):
        self.calls += 1
        part_path.write_bytes(self.content[: len(self.content) // 2])
        progress(len(self.content) // 2, len(self.content))
        if self.fail:
            raise OSError("網路中斷")
        part_path.write_bytes(self.content)
        progress(len(self.content), len(self.content))


def test_existing_valid_file_not_redownloaded(tmp_path):
    (tmp_path / "m.gguf").write_bytes(CONTENT)
    dl = FakeDownload()
    assert ensure_model(SPEC, tmp_path, lambda d, t: None, download=dl) == tmp_path / "m.gguf"
    assert dl.calls == 0


def test_missing_file_downloaded_with_progress(tmp_path):
    seen = []
    path = ensure_model(SPEC, tmp_path, lambda d, t: seen.append((d, t)), download=FakeDownload())
    assert path.read_bytes() == CONTENT and is_ready(SPEC, tmp_path)
    assert seen[-1] == (len(CONTENT), len(CONTENT))


def test_size_mismatch_redownloads(tmp_path):
    (tmp_path / "m.gguf").write_bytes(b"truncated")
    dl = FakeDownload()
    path = ensure_model(SPEC, tmp_path, lambda d, t: None, download=dl)
    assert dl.calls == 1 and path.stat().st_size == len(CONTENT)


def test_hash_mismatch_rejected(tmp_path):
    bad = b"x" * len(CONTENT)  # 大小對但內容錯
    with pytest.raises(ValueError):
        ensure_model(SPEC, tmp_path, lambda d, t: None, download=FakeDownload(content=bad))
    assert not (tmp_path / "m.gguf").exists()


def test_failed_download_leaves_no_final_file(tmp_path):
    with pytest.raises(OSError):
        ensure_model(SPEC, tmp_path, lambda d, t: None, download=FakeDownload(fail=True))
    assert not (tmp_path / "m.gguf").exists()
    assert not is_ready(SPEC, tmp_path)


def test_models_for_cpu_has_small_whisper():
    ids = {m.id for m in models_for("cpu")}
    assert {"whisper-small", "mt-cpu"} <= ids
    assert "whisper-large-v3-turbo" not in ids and "mt-gpu" not in ids


def test_models_for_cuda():
    ids = {m.id for m in models_for("cuda")}
    assert {"whisper-large-v3-turbo", "mt-gpu"} <= ids


def test_registry_whisper_repos():
    assert MODEL_REGISTRY["whisper-small"].repo == "Systran/faster-whisper-small"
    # 原 mobiuslabsgmbh/faster-whisper-large-v3-turbo 已轉址到這裡（2026-12-15 查證）
    assert MODEL_REGISTRY["whisper-large-v3-turbo"].repo == "dropbox-dash/faster-whisper-large-v3-turbo"
    assert "preprocessor_config.json" in MODEL_REGISTRY["whisper-large-v3-turbo"].files  # turbo 用 128 mel


def test_whisper_ready_requires_all_files_and_full_model_bin(tmp_path):
    spec = replace(MODEL_REGISTRY["whisper-small"], size=4)
    d = tmp_path / spec.id
    d.mkdir()
    assert not is_ready(spec, tmp_path)
    for name in ("config.json", "tokenizer.json", "vocabulary.txt"):
        (d / name).write_text("x")
    (d / "model.bin").write_text("xx")  # 下載不完整
    assert not is_ready(spec, tmp_path)
    (d / "model.bin").write_text("xxxx")
    assert is_ready(spec, tmp_path)


def test_whisper_download_fetches_every_file(tmp_path):
    spec = replace(MODEL_REGISTRY["whisper-small"], size=len(CONTENT), sha256=SPEC.sha256)
    dl = FakeDownload()
    path = ensure_model(spec, tmp_path, lambda d, t: None, download=dl)
    assert dl.calls == len(spec.files) and is_ready(spec, tmp_path)
    assert path == tmp_path / "whisper-small"


@pytest.mark.slow
def test_default_download_resumes_partial_file(tmp_path):
    from livetranslate.models import default_download

    spec = MODEL_REGISTRY["whisper-small"]
    url = spec.url("tokenizer.json")
    full = tmp_path / "full.part"
    default_download(url, full, lambda d, t: None)
    part = tmp_path / "half.part"
    part.write_bytes(full.read_bytes()[:1000])  # 模擬下載到一半中斷
    seen = []
    default_download(url, part, lambda d, t: seen.append((d, t)))
    assert part.read_bytes() == full.read_bytes()
    assert seen[0][0] > 1000  # 從 1000 位元組之後接著下載
