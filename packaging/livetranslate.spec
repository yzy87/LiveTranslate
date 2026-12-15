# PyInstaller 設定。由 packaging/build.ps1 呼叫，環境變數 LT_VARIANT = cpu | gpu。
# 產出 dist/LiveTranslate/：LiveTranslate.exe（視窗版）與 LiveTranslate-cli.exe（命令列版）共用同一份函式庫。
import os
import site
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

variant = os.environ.get("LT_VARIANT", "cpu")
root = Path(SPECPATH).parent

datas = []
datas += collect_data_files("faster_whisper")  # Silero VAD ONNX 模型
datas += collect_data_files("opencc")  # 繁簡轉換字典
binaries = []
binaries += collect_dynamic_libs("ctranslate2")
binaries += collect_dynamic_libs("onnxruntime")

if variant == "gpu":
    # 只帶 cuBLAS：Task 11 實驗顯示 faster-whisper 在 GPU 上不需要 cuDNN 子函式庫（省 1 GB 以上）
    for sp in site.getsitepackages():
        d = Path(sp) / "nvidia" / "cublas" / "bin"
        for name in ("cublas64_12.dll", "cublasLt64_12.dll"):
            if (d / name).is_file():
                binaries.append((str(d / name), "nvidia/cublas/bin"))

a = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["pyaudiowpatch", "soxr", "livetranslate.ui.app"],
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "jiwer", "sacrebleu", "torch"],
    noarchive=False,
)
pyz = PYZ(a.pure)

gui = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="LiveTranslate",
    console=False, upx=False,
)
cli = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="LiveTranslate-cli",
    console=True, upx=False,
)
coll = COLLECT(gui, cli, a.binaries, a.datas, name="LiveTranslate", upx=False)
