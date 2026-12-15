import os
import signal
import subprocess
import sys
import time

import pytest

from tests.conftest import fixture


def _run(*args, **kw):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.Popen(
        [sys.executable, "-u", "-m", "livetranslate", *args],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, **kw,
    )


@pytest.mark.slow
def test_wav_mode_prints_transcript():
    p = _run("--wav", str(fixture("en_2.wav")), "--device", "cpu", "--asr-model", "tiny.en", "--no-translate")
    out, _ = p.communicate(timeout=120)
    text = out.decode("utf-8", errors="replace")
    assert p.returncode == 0, text
    assert "genetic variation" in text and "延遲" in text


@pytest.mark.slow
def test_loopback_stops_on_ctrl_break():
    p = _run("--loopback", "--device", "cpu", "--asr-model", "tiny.en", "--no-translate",
             creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    lines = []
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        line = p.stdout.readline().decode("utf-8", errors="replace")
        lines.append(line)
        if "開始" in line or not line:
            break
    assert any("開始" in ln for ln in lines), lines
    time.sleep(1.0)
    t = time.monotonic()
    p.send_signal(signal.CTRL_BREAK_EVENT)
    p.communicate(timeout=15)
    assert time.monotonic() - t < 7  # stop(timeout=5) 加上收尾
    assert p.returncode == 0


@pytest.mark.slow
def test_wav_mode_uses_builtin_translator_by_default():
    """評審照 README 只下 --wav 就要看到中文，不必自己開翻譯伺服器。"""
    from livetranslate.models import is_ready, models_for
    from livetranslate.paths import models_dir

    if not all(is_ready(s, models_dir()) for s in models_for("cuda")):
        pytest.skip("本機沒有 GPU 模型")
    p = _run("--wav", str(fixture("en_1.wav")), "--device", "cuda")
    out, _ = p.communicate(timeout=300)
    text = out.decode("utf-8", errors="replace")
    assert p.returncode == 0, text
    assert "traffic" in text and "（翻譯失敗）" not in text
    lines = text.splitlines()
    i = next(n for n, ln in enumerate(lines) if "traffic" in ln)
    translation = lines[i + 1].strip()  # 英文下一行是中文譯文
    assert any("\u4e00" <= ch <= "\u9fff" for ch in translation), text
