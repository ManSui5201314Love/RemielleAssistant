"""任务列表的双行排版，保留原列表的键盘、选中和辅助功能。"""
from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem
from qfluentwidgets import FluentIcon, ListItemDelegate

from zzz_od.gui.widgets.remielle_theme import skin_palette, translucent

ROW_DETAIL = Qt.ItemDataRole.UserRole + 1


class TaskListDelegate(ListItemDelegate):
    """仅绘制可见条目，不为每项创建按钮和计时器。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        data = index.data(ROW_DETAIL)
        if not data:
            return
        name, period, status, enabled = data
        palette = skin_palette()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(option.rect).adjusted(1, 1, -2, -1)
            painter.setClipRect(rect)
            painter.setPen(Qt.PenStyle.NoPen)
            if selected or hover:
                painter.setBrush(QColor(palette.selected if selected else palette.hover))
                painter.drawRoundedRect(rect, 10, 10)
            if option.state & QStyle.StateFlag.State_HasFocus:
                painter.setPen(QPen(QColor(palette.violet), 1.5))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 9, 9)
            title_font = QFont(option.font)
            title_font.setPointSizeF(11.5)
            title_font.setWeight(QFont.Weight.DemiBold if selected else QFont.Weight.Medium)
            caption_font = QFont(option.font)
            caption_font.setPointSizeF(10.5)
            color = {'已完成': palette.success, '运行中': palette.violet, '待配置': palette.gold,
                     '失败': palette.error, '运行记录读取失败': palette.error}.get(status, palette.muted)
            task_id = index.data(Qt.ItemDataRole.UserRole)
            icon, tone = {
                'coffee': (FluentIcon.CAFE, palette.gold),
                'random_play': (FluentIcon.MOVIE, palette.rose),
                'email': (FluentIcon.MAIL, palette.violet),
                'charge_plan': (FluentIcon.POWER_BUTTON, palette.aqua),
                'engagement_reward': (FluentIcon.HEART, palette.rose),
                'redemption_code': (FluentIcon.TAG, palette.gold),
                'scratch_card': (FluentIcon.LABEL, palette.gold),
            }.get(task_id, (FluentIcon.FLAG, palette.rose) if period == '每周'
                  else (FluentIcon.CALENDAR, palette.violet))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(translucent(tone, 32))
            painter.drawEllipse(QRectF(rect.left()+10, rect.center().y()-15, 30, 30))
            icon.render(painter, QRectF(rect.left()+17, rect.center().y()-8, 16, 16), fill=tone)
            width = int(rect.width()) - 62
            caption = f'{period} · {status}'
            if enabled:
                FluentIcon.ACCEPT.render(painter, QRectF(rect.right() - 25, rect.y() + 12, 14, 14), fill=palette.violet)
            elif status in {'失败', '运行记录读取失败', '运行中', '正在初始化'}:
                caption = f'未启用 · {status}'
            else:
                caption, color = f'{period} · 未启用', palette.muted
            for text, font, ink, offset, available in (
                (name, title_font, palette.text, 4, width - (22 if enabled else 0)),
                (caption, caption_font, color, 29, width),
            ):
                painter.setFont(font)
                painter.setPen(QColor(ink))
                painter.drawText(QRectF(rect.left() + 50, rect.top() + offset, available, 23),
                                 Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                                 QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, available))
        finally:
            painter.restore()
