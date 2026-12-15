"""本次逐字稿：記錄每一句，匯出成 .txt 或 .srt。"""
from pathlib import Path

from .types import SubtitleLine

FAILED = "（翻譯失敗）"


def _srt_time(t: float) -> str:
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _hms(t: float) -> str:
    s = int(t)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class TranscriptLog:
    def __init__(self) -> None:
        self.lines: list[SubtitleLine] = []

    def add(self, line: SubtitleLine) -> None:
        self.lines.append(line)

    def to_srt(self) -> str:
        blocks = []
        for i, ln in enumerate(self.lines, 1):
            tr = ln.translation if ln.translation is not None else FAILED
            blocks.append(f"{i}\n{_srt_time(ln.start)} --> {_srt_time(ln.end)}\n{ln.source}\n{tr}\n")
        return "\n".join(blocks)

    def to_txt(self) -> str:
        out = []
        for ln in self.lines:
            tr = ln.translation if ln.translation is not None else FAILED
            out.append(f"[{_hms(ln.start)}] {ln.source}\n{' ' * 11}{tr}\n")
        return "".join(out)

    def save(self, path: Path) -> None:
        text = self.to_srt() if path.suffix.lower() == ".srt" else self.to_txt()
        # UTF-8 with BOM：Windows 記事本與多數播放器才能正確辨識中文
        path.write_text(text, encoding="utf-8-sig", newline="\n")
