"""首页任务行：整行可点击，名称和状态分别对齐。"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    TransparentPushButton,
    qconfig,
)

from zzz_od.gui.widgets.remielle_theme import apply_control_skin, skin_palette


class RemielleTaskRow(TransparentPushButton):
    """沿用按钮的鼠标、键盘和焦点行为，长任务名省略并保留提示。"""

    def __init__(
        self,
        name: str,
        status: str,
        icon: FluentIcon,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._name: str = name
        self.setFixedHeight(50)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(10)
        self.status_icon: IconWidget = IconWidget(icon, self)
        self.status_icon.setFixedSize(16, 16)
        self.name_label: BodyLabel = BodyLabel(name, self)
        self.name_label.setMinimumWidth(0)
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.status_label: CaptionLabel = CaptionLabel(status, self)
        self.status_label.setFixedHeight(26)
        arrow = IconWidget(FluentIcon.CHEVRON_RIGHT, self)
        arrow.setFixedSize(10, 10)
        for widget, stretch in (
            (self.status_icon, 0), (self.name_label, 1),
            (self.status_label, 0), (arrow, 0),
        ):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(widget, stretch)
        apply_control_skin(self)
        self.update_content(name, status, icon)
        qconfig.themeChangedFinished.connect(self._refresh_theme)

    def update_content(self, name: str, status: str, icon: FluentIcon) -> None:
        """原位更新记录，保持正在使用的鼠标、键盘焦点和整行点击行为。"""
        self._name = name
        self.setAccessibleName(f'{name}，{status}')
        self.setToolTip(f'{name}：{status}，点击查看任务')
        self.status_icon.setIcon(icon)
        self.status_label.setText(status)
        self._refresh_theme()
        self._update_name()

    def _refresh_theme(self) -> None:
        palette = skin_palette()
        self.name_label.setTextColor(palette.text, palette.text)
        color = {'已完成': palette.success, '失败': palette.error, '运行中': palette.violet,
                 '记录不可用': palette.gold}.get(self.status_label.text(), palette.muted)
        self.status_label.setTextColor(color, color)

    def _update_name(self) -> None:
        self.name_label.setText(self.name_label.fontMetrics().elidedText(
            self._name, Qt.TextElideMode.ElideRight, self.name_label.width()
        ))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_name()
