"""管理內附的 llama-server 子行程：啟動、等待就緒、停止。

用 Windows Job Object 綁住子行程：主程式就算當掉，llama-server 也會跟著結束，不會殘留。
"""
import ctypes
import socket
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

import httpx

_CREATE_NO_WINDOW = 0x08000000


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tail(path: Path, n: int = 20) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-n:])


class _Job:
    """KILL_ON_JOB_CLOSE 的 Job Object：持有者（本行程）結束時，裡面的行程一起被關掉。"""

    def __init__(self) -> None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        self._k32 = k32
        self.handle = k32.CreateJobObjectW(None, None)

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "r_ops", "w_ops", "o_ops", "r_bytes", "w_bytes", "o_bytes")]

        class BASIC(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class EXTENDED(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BASIC),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info))

    def add(self, pid: int) -> None:
        h = self._k32.OpenProcess(0x0100 | 0x0001, False, pid)  # SET_QUOTA | TERMINATE
        if h:
            self._k32.AssignProcessToJobObject(self.handle, h)
            self._k32.CloseHandle(h)


_job: _Job | None = None


def _job_object() -> _Job | None:
    global _job
    if _job is None:
        try:
            _job = _Job()
        except OSError:
            return None
    return _job


class LlamaServer:
    def __init__(
        self,
        exe: Path,
        model: Path,
        port: int = 0,
        n_gpu_layers: int = 0,
        ctx_size: int = 2048,
        log_path: Path | None = None,
    ) -> None:
        self.exe = Path(exe).resolve()
        self.model = Path(model).resolve()
        self.port = port
        self.n_gpu_layers = n_gpu_layers
        self.ctx_size = ctx_size
        self.log_path = log_path or Path(tempfile.gettempdir()) / "livetranslate-llama-server.log"
        self.process: subprocess.Popen | None = None
        self._log = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def command(self) -> list[str]:
        return [
            str(self.exe), "-m", str(self.model),
            "--host", "127.0.0.1", "--port", str(self.port),
            "-ngl", str(self.n_gpu_layers), "-c", str(self.ctx_size),
            "--parallel", "1", "--no-webui", "--reasoning-budget", "0",
        ]

    def start(self) -> None:
        if not self.exe.is_file():
            raise RuntimeError(f"找不到翻譯引擎：{self.exe}")
        if self.port == 0:
            self.port = _free_port()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "w", encoding="utf-8", errors="replace")
        try:
            self.process = subprocess.Popen(
                self.command(),
                stdout=self._log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                cwd=str(self.exe.parent),
                creationflags=_CREATE_NO_WINDOW,
            )
        except OSError as e:
            self._log.close()
            raise RuntimeError(f"無法啟動翻譯引擎：{e}") from e
        job = _job_object()
        if job is not None:
            job.add(self.process.pid)

    def wait_ready(self, timeout: float = 120) -> None:
        deadline = time.monotonic() + timeout
        health = f"http://127.0.0.1:{self.port}/health"
        while time.monotonic() < deadline:
            if self.process is None or self.process.poll() is not None:
                code = None if self.process is None else self.process.returncode
                self._log.flush()
                raise RuntimeError(f"翻譯引擎啟動失敗（代碼 {code}）：\n{_tail(self.log_path)}")
            try:
                if httpx.get(health, timeout=1.0, trust_env=False).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        raise RuntimeError(f"翻譯引擎在 {timeout:.0f} 秒內沒有就緒：\n{_tail(self.log_path)}")

    def stop(self) -> None:
        p = self.process
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)
        if self._log is not None and not self._log.closed:
            self._log.close()

def find_llama_exe(device: str) -> Path | None:
    """打包後在 exe 旁的 llama/；開發時在 packaging/vendor/llama-cuda 或 llama-cpu。"""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
        candidates = [base / "llama" / "llama-server.exe"]
    else:
        vendor = Path(__file__).resolve().parents[2] / "packaging" / "vendor"
        order = ["llama-cuda", "llama-cpu"] if device == "cuda" else ["llama-cpu", "llama-cuda"]
        candidates = [vendor / d / "llama-server.exe" for d in order]
    return next((c for c in candidates if c.is_file()), None)
