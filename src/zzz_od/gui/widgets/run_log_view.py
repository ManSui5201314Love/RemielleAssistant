"""运行页只对本地可见日志做筛选，无文件读写。"""
from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel

from one_dragon.utils.os_utils import get_work_dir
from one_dragon_qt.widgets.log_display_card import LogDisplayCard
from zzz_od.gui.widgets.remielle_mascot import DEFAULT_ASSET_DIR
from zzz_od.gui.widgets.remielle_theme import DARK_PALETTE, LIGHT_PALETTE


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
        self._sync_empty()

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
        self._query = text.strip().casefold()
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
        # 滑出窗口的命中项也要从筛选结果中移除。
        overflow = max(0, len(self._recent) + len(pending) - self.maximumBlockCount())
        replace = bool(overflow and (self._query or self._warnings_only)
                       and any(self._matches(self._recent[i]) for i in range(overflow)))
        self._recent.extend(pending)
        self._render(list(self._recent) if replace else pending, replace)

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
            blocks = ''.join(f'<p style="margin:0">{self._format_logs([line])}</p>' for line in matches)
            self.appendHtml(blocks)
        bar.setValue(bar.maximum() if follow else min(before, bar.maximum()))
