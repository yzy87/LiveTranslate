"""偵測能不能用 NVIDIA 顯示卡。任何錯誤都視為不能用，改走 CPU。"""
import ctypes
import logging
import os
import site
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

log = logging.getLogger(__name__)

_NVIDIA_SUBDIRS = ("cublas", "cudnn", "cuda_nvrtc")
_REQUIRED_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll")


def _candidate_roots() -> list[Path]:
    roots = [Path(p) for p in site.getsitepackages()]
    if getattr(sys, "frozen", False):  # PyInstaller：DLL 放在 _internal/nvidia/*/bin
        roots.insert(0, Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)))
    return roots


@lru_cache(maxsize=1)
def setup_cuda_dlls() -> list[str]:
    """把 pip 安裝的 NVIDIA 函式庫加入 DLL 搜尋路徑（只做一次）。回傳加入的資料夾。"""
    added = []
    for root in _candidate_roots():
        for sub in _NVIDIA_SUBDIRS:
            d = root / "nvidia" / sub / "bin"
            if d.is_dir():
                os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
                added.append(str(d))
    return added


def _cuda_device_count() -> int:
    import ctranslate2

    return ctranslate2.get_cuda_device_count()


def _cuda_libs_loadable() -> bool:
    setup_cuda_dlls()
    try:
        for name in _REQUIRED_DLLS:
            ctypes.WinDLL(name)
        return True
    except OSError:
        return False


def detect_device() -> Literal["cuda", "cpu"]:
    try:
        if _cuda_device_count() > 0 and _cuda_libs_loadable():
            return "cuda"
    except Exception as e:  # 驅動、DLL 等任何問題都退回 CPU
        log.info("無法使用 CUDA，改用 CPU：%s", e)
    return "cpu"
