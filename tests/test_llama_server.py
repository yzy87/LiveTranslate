import sys
from pathlib import Path

import httpx
import pytest

from livetranslate.llama_server import LlamaServer

ROOT = Path(__file__).resolve().parents[1]
CPU_EXE = ROOT / "packaging" / "vendor" / "llama-cpu" / "llama-server.exe"
SMALL_GGUF = ROOT / "eval" / "data" / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"


def test_process_that_exits_early_raises_with_stderr(tmp_path):
    """執行檔一啟動就結束時，wait_ready 要很快報錯並附上輸出，不能空等。"""
    script = tmp_path / "fail.py"
    script.write_text("import sys; print('model file broken', file=sys.stderr); sys.exit(3)")

    class FailingServer(LlamaServer):
        def command(self) -> list[str]:
            return [sys.executable, str(script)]

    srv = FailingServer(Path(sys.executable), tmp_path / "x.gguf")
    srv.start()
    with pytest.raises(RuntimeError, match="model file broken"):
        srv.wait_ready(10)
    srv.stop()


def test_missing_exe_raises(tmp_path):
    with pytest.raises(RuntimeError):
        LlamaServer(tmp_path / "nope.exe", tmp_path / "x.gguf").start()


@pytest.mark.slow
def test_llama_server_starts_and_stops():
    srv = LlamaServer(CPU_EXE, SMALL_GGUF)
    srv.start()
    try:
        srv.wait_ready(120)
        assert httpx.get(srv.base_url.replace("/v1", "/health")).status_code == 200
        assert srv.base_url.startswith("http://127.0.0.1:")
    finally:
        srv.stop()
    assert srv.process.poll() is not None


def test_relative_model_path_made_absolute(tmp_path, monkeypatch):
    """llama-server 在自己的資料夾執行，傳相對路徑會找不到模型。"""
    monkeypatch.chdir(tmp_path)
    cmd = LlamaServer(Path("x/llama-server.exe"), Path("models/m.gguf")).command()
    model_arg = Path(cmd[cmd.index("-m") + 1])
    assert model_arg.is_absolute() and model_arg == tmp_path / "models" / "m.gguf"
    assert Path(cmd[0]).is_absolute()
