"""Task 0 硬體相容性實驗：CUDA 版 faster-whisper、CPU 版、系統聲音 loopback。

用法：uv run python spikes/gpu_check.py
"""
import time
import threading
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf

FIX = Path("tests/fixtures/en_1.wav")
OUT = Path("spikes/out")


def step(name, fn):
    t = time.perf_counter()
    try:
        r = fn()
        print(f"[OK]   {name}  ({time.perf_counter() - t:.2f}s)  {r}")
    except Exception as e:  # noqa: BLE001 — 實驗腳本，要把所有失敗都印出來
        print(f"[FAIL] {name}  ({time.perf_counter() - t:.2f}s)  {e!r}")
        traceback.print_exc(limit=3)


def add_nvidia_dlls():
    import os
    import site

    for sp in site.getsitepackages():
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            d = Path(sp) / "nvidia" / sub / "bin"
            if d.is_dir():
                os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


def cuda_count():
    import ctranslate2

    return ctranslate2.get_cuda_device_count()


def transcribe(model, device, compute_type):
    from faster_whisper import WhisperModel

    t = time.perf_counter()
    m = WhisperModel(model, device=device, compute_type=compute_type)
    load = time.perf_counter() - t
    audio, _ = sf.read(FIX, dtype="float32")
    res = []
    for _ in range(2):  # 第二次才是暖機後的速度
        t = time.perf_counter()
        segs, info = m.transcribe(audio, language="en", beam_size=1)
        text = " ".join(s.text.strip() for s in segs)
        res.append(time.perf_counter() - t)
    return f"load={load:.1f}s run1={res[0]:.2f}s run2={res[1]:.2f}s text={text!r}"


def loopback(seconds=5):
    import pyaudiowpatch as pa

    p = pa.PyAudio()
    try:
        wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
        spk = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        lb = next(d for d in p.get_loopback_device_info_generator() if spk["name"] in d["name"])
        sr, ch = int(lb["defaultSampleRate"]), lb["maxInputChannels"]
        st = p.open(format=pa.paFloat32, channels=ch, rate=sr, input=True,
                    input_device_index=lb["index"], frames_per_buffer=1024)
        audio, fsr = sf.read(FIX, dtype="float32")  # 同時用預設喇叭播放 fixture，才有聲音可錄
        out = p.open(format=pa.paFloat32, channels=1, rate=fsr, output=True)
        player = threading.Thread(target=lambda: out.write(audio.tobytes()), daemon=True)
        player.start()
        frames = [st.read(1024, exception_on_overflow=False) for _ in range(int(sr / 1024 * seconds))]
        st.stop_stream()
        st.close()
        player.join(10)
        out.close()
    finally:
        p.terminate()
    data = np.frombuffer(b"".join(frames), dtype=np.float32)
    OUT.mkdir(parents=True, exist_ok=True)
    sf.write(OUT / "loopback.wav", data.reshape(-1, ch), sr)
    return f"device={lb['name']!r} sr={sr} ch={ch} rms={float(np.sqrt(np.mean(data ** 2))):.4f}"


if __name__ == "__main__":
    add_nvidia_dlls()
    step("ctranslate2 CUDA device count", cuda_count)
    step("large-v3-turbo / cuda / float16", lambda: transcribe("large-v3-turbo", "cuda", "float16"))
    step("small / cpu / int8", lambda: transcribe("small", "cpu", "int8"))
    step("loopback 5s（同時播放 fixture）", loopback)
