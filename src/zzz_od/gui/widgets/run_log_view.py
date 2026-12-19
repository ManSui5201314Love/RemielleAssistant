"""运行页只对本地可见日志做筛选，无文件读写。"""
from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QTextCursor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, qconfig

from one_dragon.utils.os_utils import get_work_dir
from one_dragon_qt.widgets.log_display_card import LogDisplayCard
from zzz_od.gui.widgets.remielle_mascot import DEFAULT_ASSET_DIR
from zzz_od.gui.widgets.remielle_theme import DARK_PALETTE, LIGHT_PALETTE, skin_palette


class RunLogView(LogDisplayCard):
    """最近 192 条记录随过滤条件重新显示，新日志按批次追加。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._recent: deque[str] = deque(maxlen=self.maximumBlockCount())
        self.receiver.setFormatter(logging.Formatter('[%(levelname)s] %(message)s'))
        self._query: str = ''
        self._warnings_only: bool = False
        # 只读首帧，空闲时不启动第二个动画计时器。
        self.empty = QWidget(self.viewport())
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        QVBoxLayout(self.viewport()).addWidget(self.empty)
        column = QVBoxLayout(self.empty)
        column.setContentsMargins(0, 0, 0, 0)
        column.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QPixmap(str(Path(get_work_dir()) / DEFAULT_ASSET_DIR / '04.gif'))
        if not image.isNull():
            illustration = QLabel(self.empty)
            illustration.setPixmap(image.scaledToHeight(96, Qt.TransformationMode.SmoothTransformation))
            column.addWidget(illustration, 0, Qt.AlignmentFlag.AlignHCenter)
        self.message = CaptionLabel(self.empty)
        self.message.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        column.addWidget(self.message, 0, Qt.AlignmentFlag.AlignHCenter)
        self.setPlaceholderText('')
        self.textChanged.connect(self._sync_empty)
        qconfig.themeChangedFinished.connect(self.refresh_colors)
        self._sync_empty()

    def init_color(self) -> None:
        palette = skin_palette()
        self._color = palette.success
        self._error_color = palette.error

    def refresh_colors(self) -> None:
        """已插入的富文本需要重新着色，换肤不丢失阅读位置与选区。"""
        self.init_color()
        if self.document().isEmpty():
            return
        cursor = self.textCursor()
        position, anchor = cursor.position(), cursor.anchor()
        offset = self.verticalScrollBar().value()
        self._render(list(self._recent), replace=True)
        end = self.document().characterCount() - 1
        cursor = self.textCursor()
        cursor.setPosition(min(anchor, end))
        cursor.setPosition(min(position, end), QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.verticalScrollBar().setValue(offset)

    def _sync_empty(self) -> None:
        empty = self.document().isEmpty()
        self.empty.setVisible(empty)
        if empty:
            filtered = self._query or self._warnings_only
            self.message.setText('没有符合条件的日志' if filtered else '等待任务输出日志')

    def clear(self) -> None:
        self._recent.clear()
        super().clear()

    def set_filter(self, text: str, warnings_only: bool) -> None:
        query = text.strip().casefold()
        if (query, warnings_only) == (self._query, self._warnings_only):
            return
        self._query = query
        self._warnings_only = warnings_only
        self._render(list(self._recent), replace=True)
        self._sync_empty()

    def _matches(self, line: str) -> bool:
        if self._warnings_only and not line.startswith(('[WARNING]', '[ERROR]', '[CRITICAL]')):
            return False
        return not self._query or self._query in line.casefold()

    def update_logs(self) -> None:
        pending = self.receiver.get_new_logs()
        if not pending:
            return
        pending = pending[-self.maximumBlockCount():]
        # 未筛选时让 Qt 自动限制文本块。筛选后只移除过期命中项，保留其余选区。
        overflow = max(0, len(self._recent) + len(pending) - self.maximumBlockCount())
        if overflow and (self._query or self._warnings_only):
            expired = sum(self._matches(self._recent[i]) for i in range(overflow))
            if expired >= self.blockCount():
                super().clear()
            elif expired:
                cursor = QTextCursor(self.document())
                cursor.setPosition(self.document().findBlockByNumber(expired).position(), QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
        self._recent.extend(pending)
        self._render(pending, replace=False)

    def _render(self, lines: list[str], replace: bool) -> None:
        matches = [line for line in lines if self._matches(line)]
        if not replace and not matches:
            return
        follow = self.auto_scroll and not self.textCursor().hasSelection()
        bar = self.verticalScrollBar()
        before = bar.value()
        if replace:
            super().clear()
        if matches:
            # 每条消息单独占一个文本块，Qt 的最大块数才与记录数一致。
            blocks = ''.join(f'<p style="margin:0; font-size:11pt">{self._format_logs([line])}</p>' for line in matches)
            self.appendHtml(blocks)
        bar.setValue(bar.maximum() if follow else min(before, bar.maximum()))
