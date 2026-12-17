"""浮動字幕視窗：無邊框、永遠在最上層、半透明背景、可拖曳。

顯示最近兩句的原文與翻譯；正在講的那句有辨識結果時，改成最新一句＋講到一半的英文（灰色斜體）。
"""
import html
from collections import deque
from typing import Callable

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..transcript import FAILED
from ..types import SubtitleLine

_MAX_LINES = 2


class SubtitleOverlay(QWidget):
    def __init__(self, on_geometry_changed: Callable[[list[int]], None] | None = None) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("LiveTranslate 字幕")
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self._on_geometry_changed = on_geometry_changed
        self._lines: deque[SubtitleLine] = deque(maxlen=_MAX_LINES)
        self._partial: tuple[int, str] | None = None  # (seq, 講到一半的英文)
        self._last_seq = 0  # 已顯示的完整字幕中最大的 seq
        self._drag_offset: QPoint | None = None
        self._font_size = 28
        self._opacity = 0.75

        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setTextFormat(Qt.TextFormat.RichText)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 12, 24, 12)
        layout.addWidget(self._label)
        self.resize(1000, 180)
        self._render()

    # ---- 內容 ----
    def show_line(self, line: SubtitleLine) -> None:
        self._lines.append(line)
        self._last_seq = max(self._last_seq, line.seq)
        if self._partial is not None and self._partial[0] <= line.seq:
            self._partial = None
        self._render()

    def show_partial(self, seq: int, text: str) -> None:
        """text 為空字串表示清掉；完整字幕已出現的那句（seq 較舊）不再顯示。"""
        if seq <= self._last_seq:
            return
        if text:
            self._partial = (seq, text)
        elif self._partial is not None and self._partial[0] <= seq:
            self._partial = None
        else:
            return
        self._render()

    def clear_partial(self) -> None:
        """停止或出錯：不會再有完整字幕來取代講到一半的英文，直接清掉。"""
        if self._partial is not None:
            self._partial = None
            self._render()

    def clear(self) -> None:
        self._lines.clear()
        self._partial = None
        self._last_seq = 0
        self._render()

    def _visible_lines(self) -> list[SubtitleLine]:
        lines = list(self._lines)
        return lines[-1:] if self._partial is not None else lines  # 高度大致不變

    def plain_text(self) -> str:
        parts = []
        for ln in self._visible_lines():
            parts.append(ln.source)
            parts.append(ln.translation if ln.translation is not None else FAILED)
        if self._partial is not None:
            parts.append(self._partial[1] + "…")
        return "\n".join(parts)

    def set_style(self, font_size: int, opacity: float) -> None:
        self._font_size = font_size
        self._opacity = max(0.0, min(1.0, opacity))
        self._render()
        self.update()

    def _render(self) -> None:
        en = max(10, round(self._font_size / 1.2))  # 中文是英文的 1.2 倍
        zh = self._font_size
        blocks = []
        lines = self._visible_lines()
        for i, ln in enumerate(lines):
            latest = i == len(lines) - 1  # 舊句調暗，眼睛先看到最新一句
            src = html.escape(ln.source)
            if ln.translation is None:
                tr = f'<span style="color:{"#9a9a9a" if latest else "#6e6e6e"}">{html.escape(FAILED)}</span>'
            else:
                tr = f'<span style="color:{"#ffe27a" if latest else "#a8986a"}">{html.escape(ln.translation)}</span>'
            blocks.append(
                f'<div style="font-size:{en}px; color:{"#f2f2f2" if latest else "#9a9a9a"}">{src}</div>'
                f'<div style="font-size:{zh}px; font-weight:600; margin-bottom:6px">{tr}</div>'
            )
        if self._partial is not None:
            blocks.append(
                f'<div style="font-size:{en}px; color:#c8c8c8; font-style:italic">'
                f'{html.escape(self._partial[1])}…</div>'
            )
        if not blocks:
            blocks.append(f'<div style="font-size:{en}px; color:#bbbbbb">字幕會顯示在這裡，可拖曳移動</div>')
        self._label.setText("".join(blocks))
        self._fit_height()

    def _fit_height(self) -> None:
        """依內容調整高度，下緣固定不動（字幕通常放在畫面下方，往上長）。"""
        m = self.layout().contentsMargins() if self.layout() else None
        if m is None:
            return
        # 改文字後版面要等下一輪事件才重算。不先重算的話，最小高度還是舊內容的，內容變短時
        # 高度被夾住、位置卻照新高度往下移，字幕會一路往下跑（使用者回報跑到另一個螢幕）。
        # 重算時 Qt 可能自己把視窗往下撐高，所以下緣要在重算之前記下來。
        g = self.geometry()
        self.layout().activate()
        inner = self.width() - m.left() - m.right()
        need = self._label.heightForWidth(inner) + m.top() + m.bottom()
        need = max(need, 80)
        if self.geometry() != QRect(g.x(), g.bottom() - need + 1, g.width(), need):
            self.setGeometry(g.x(), g.bottom() - need + 1, g.width(), need)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._fit_height()

    # ---- 外觀 ----
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, round(255 * self._opacity)))
        p.drawRoundedRect(self.rect(), 12, 12)

    # ---- 拖曳 ----
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self.move(e.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self._emit_geometry()

    def _emit_geometry(self) -> None:
        if self._on_geometry_changed:
            g = self.geometry()
            self._on_geometry_changed([g.x(), g.y(), g.width(), g.height()])

    def restore_geometry(self, geom: list[int] | None) -> None:
        """還原位置；位置不在任何螢幕內（例如拔掉外接螢幕）時，改放主螢幕下方中央。"""
        if geom:
            rect = QRect(*geom)
            if any(s.availableGeometry().intersects(rect) for s in QGuiApplication.screens()):
                self.setGeometry(rect)
                return
        primary = QGuiApplication.primaryScreen()
        if primary is not None:
            a = primary.availableGeometry()
            w, h = min(1000, a.width() - 40), 180
            self.setGeometry(a.x() + (a.width() - w) // 2, a.y() + a.height() - h - 60, w, h)
