"""首页任务行：整行可点击，名称和状态分别对齐。"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    TransparentPushButton,
    qconfig,
)

from zzz_od.gui.widgets.remielle_theme import (
    apply_control_skin,
    skin_palette,
    translucent,
)


class RouteStop(QWidget):
    """序号是原清单位置，筛选只改变连线；完成与失败还有不同形状的标记。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(38, 48)
        self._stop = (1, True, True)
        self._status = ''

    def position(self, number: int, first: bool, last: bool) -> None:
        if (number, first, last) != self._stop:
            self._stop = (number, first, last)
            self.update()

    def set_status(self, status: str) -> None:
        self._status = status
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = skin_palette()
        number, first, last = self._stop
        done = self._status == '已完成'
        failed = self._status in {'失败', '记录不可用'}
        color = (palette.success if done else palette.error if failed else
                 palette.gold if self._status == '待配置' else palette.violet)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(palette.edge), 2))
        if not first:
            painter.drawLine(19, 0, 19, 10)
        if not last:
            painter.drawLine(19, 38, 19, 48)
        painter.setPen(QPen(QColor(color), 1.6))
        painter.setBrush(QColor(color) if done else translucent(color, 23))
        if self._status == '运行中':
            painter.drawEllipse(QPointF(19, 24), 17, 17)
        painter.drawEllipse(QPointF(19, 24), 13, 13)
        if done:
            pen = QPen(QColor(palette.panel_top), 2.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            mark = QPainterPath(QPointF(13, 24))
            mark.lineTo(17, 28)
            mark.lineTo(25, 20)
            painter.drawPath(mark)
        else:
            font = self.font()
            font.setPixelSize(13)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, '!' if failed else f'{number:02d}')


class RemielleTaskRow(TransparentPushButton):
    """沿用按钮的鼠标、键盘和焦点行为，长任务名省略并保留提示。"""

    def __init__(
        self,
        name: str,
        status: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._name: str = name
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(10)
        self.stop = RouteStop(self)
        self.name_label: BodyLabel = BodyLabel(name, self)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setMinimumWidth(0)
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.status_label: CaptionLabel = CaptionLabel(status, self)
        self.status_label.setFixedHeight(26)
        arrow = IconWidget(FluentIcon.CHEVRON_RIGHT, self)
        arrow.setFixedSize(10, 10)
        for widget, stretch in (
            (self.stop, 0), (self.name_label, 1),
            (self.status_label, 0), (arrow, 0),
        ):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(widget, stretch)
        apply_control_skin(self)
        self.update_content(name, status)
        qconfig.themeChangedFinished.connect(self._refresh_theme)

    def update_content(self, name: str, status: str) -> None:
        """原位更新记录，保持正在使用的鼠标、键盘焦点和整行点击行为。"""
        self._name = name
        self.setAccessibleName(f'{name}，{status}')
        self.setToolTip(f'{name}：{status}，点击查看任务')
        self.stop.set_status(status)
        self.status_label.setText(status)
        self._refresh_theme()
        self._update_name()

    def _refresh_theme(self) -> None:
        palette = skin_palette()
        self.stop.update()
        self.name_label.setTextColor(palette.text, palette.text)
        color = {'已完成': palette.success, '失败': palette.error, '运行中': palette.violet,
                 '待配置': palette.gold, '记录不可用': palette.gold}.get(self.status_label.text(), palette.muted)
        self.status_label.setTextColor(color, color)

    def _update_name(self) -> None:
        self.name_label.setText(self.name_label.fontMetrics().elidedText(
            self._name, Qt.TextElideMode.ElideRight, self.name_label.width()
        ))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_name()
