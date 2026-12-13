"""米游社扫码与便笺视图；主窗口、账号页和桌宠复用同一状态。"""
from __future__ import annotations

from pathlib import Path

import cv2
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QHideEvent, QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    ScrollArea,
    SubtitleLabel,
    qconfig,
)

from one_dragon.utils.os_utils import get_work_dir
from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.gui.widgets.miyoushe_dashboard import MiyousheRecordsView
from zzz_od.gui.widgets.remielle_mascot import DEFAULT_ASSET_DIR
from zzz_od.gui.widgets.remielle_theme import (
    apply_control_skin,
    apply_primary_skin,
    skin_palette,
)


class MiyoushePanel(QWidget):
    """只呈现已清理的快照；不显示、复制或向模型传递登录凭据。"""

    def __init__(self, controller: MiyousheController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller: MiyousheController = controller
        self._qr_url: str = ''
        self.setObjectName('miyoushePanel')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)
        self._layout = layout
        self._top_space = QWidget(self)
        self._top_space.setFixedHeight(32)
        layout.addWidget(self._top_space)
        self.illustration = QLabel(self)
        picture = QPixmap(str(Path(get_work_dir()) / DEFAULT_ASSET_DIR / '02.gif'))
        if not picture.isNull():
            self.illustration.setPixmap(picture.scaledToHeight(128, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(self.illustration, 0, Qt.AlignmentFlag.AlignHCenter)
        self.heading = SubtitleLabel('连接米游社', self)
        layout.addWidget(self.heading)
        self.account_label: CaptionLabel = CaptionLabel(self)
        self.account_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.account_label)
        self.instruction = BodyLabel('用米游社 App 扫码，查看电量、代理人和调频记录。', self)
        self.instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.instruction.setWordWrap(True)
        layout.addWidget(self.instruction)
        self.qr_box: QFrame = QFrame(self)
        self.qr_box.setObjectName('miyousheQR')
        qr_layout = QVBoxLayout(self.qr_box)
        qr_layout.setContentsMargins(12, 12, 12, 12)
        self.qr_label: QLabel = QLabel(self.qr_box)
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setFixedSize(264, 264)
        self.qr_label.setWordWrap(True)
        self.qr_label.setTextFormat(Qt.TextFormat.PlainText)
        self.qr_label.setAccessibleName('米游社登录二维码')
        qr_layout.addWidget(self.qr_label)
        layout.addWidget(self.qr_box, 0, Qt.AlignmentFlag.AlignHCenter)
        self.status_label: BodyLabel = BodyLabel(self)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.role_combo: ComboBox = ComboBox(self)
        self.role_combo.setAccessibleName('当前账号绑定的绝区零角色')
        self.role_combo.currentIndexChanged.connect(self._select_role)
        layout.addWidget(self.role_combo)
        self.notes_cards: QWidget = QWidget(self)
        grid = QGridLayout(self.notes_cards)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.note_values: dict[str, SubtitleLabel] = {}
        self.note_bars: dict[str, ProgressBar] = {}
        for index, (key, title) in enumerate((('energy', '电量'), ('engagement', '今日活跃度'),
                                            ('bounty_commission', '悬赏委托'), ('weekly_task', '每周任务'),
                                            ('survey_points', '调查点数'), ('daily', '街区日常'))):
            card = QWidget(self.notes_cards)
            column = QVBoxLayout(card)
            column.setContentsMargins(14, 12, 14, 12)
            column.setSpacing(6)
            column.addWidget(CaptionLabel(title, card))
            value = SubtitleLabel('未知', card)
            value.setWordWrap(True)
            value.setTextFormat(Qt.TextFormat.PlainText)
            self.note_values[key] = value
            column.addWidget(value)
            bar = ProgressBar(card)
            bar.setFixedHeight(4)
            self.note_bars[key] = bar
            column.addWidget(bar)
            grid.addWidget(card, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addWidget(self.notes_cards)
        self.notes_source: CaptionLabel = CaptionLabel(self)
        self.notes_source.setWordWrap(True)
        layout.addWidget(self.notes_source)
        self.notes_label: BodyLabel = BodyLabel(self)
        self.notes_label.setWordWrap(True)
        self.notes_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notes_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.notes_label)
        self.records = MiyousheRecordsView(controller, self)
        layout.addWidget(self.records)
        self._buttons = buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.setSpacing(8)
        self.login_button: PrimaryPushButton = PrimaryPushButton('获取二维码', self)
        apply_primary_skin(self.login_button)
        self.cancel_button: PushButton = PushButton('取消', self)
        self.refresh_button: PushButton = PushButton('同步游戏数据', self)
        self.logout_button: PushButton = PushButton('退出本机登录', self)
        for button in (self.login_button, self.cancel_button, self.refresh_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.insertLayout(layout.indexOf(self.notes_cards), buttons)
        layout.addWidget(self.logout_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()
        self.login_button.setToolTip('登录仅绑定当前小助手账号，切换账号需分别扫码。凭据由 Windows 加密保存在本机。')
        self.refresh_button.setToolTip('AI 只读取验证过的游戏摘要。调频记录受接口范围限制，游戏快照不代表自动任务已完成。')
        self.login_button.clicked.connect(controller.start_login)
        self.cancel_button.clicked.connect(controller.cancel)
        self.refresh_button.clicked.connect(controller.refresh_dashboard)
        self.logout_button.clicked.connect(controller.logout)
        controller.changed.connect(self.refresh)
        qconfig.themeChangedFinished.connect(self._apply_theme)
        apply_control_skin(self)
        self._apply_theme()
        self.refresh()

    def _apply_theme(self) -> None:
        palette = skin_palette()
        self.setStyleSheet(f'QWidget#miyoushePanel {{ background: {palette.panel_top}; border-radius: 14px; }}'
                           f'QFrame#miyousheQR {{ background: white; border: 1px solid {palette.edge}; border-radius: 12px; }}')
        self.qr_label.setStyleSheet('color: #625b70; background: white; border: none;')
        self.notes_source.setTextColor(palette.muted, palette.muted)
        for key, value in self.note_values.items():
            value.setTextColor(palette.text, palette.text)
            self.note_bars[key].setCustomBarColor(palette.violet, palette.violet)

    def _set_qr(self, url: str) -> None:
        if url == self._qr_url:
            return
        self._qr_url = url
        self.qr_label.clear()
        if not url:
            return
        matrix = cv2.QRCodeEncoder_create().encode(url)
        matrix = cv2.copyMakeBorder(matrix, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
        image = QImage(matrix.data, matrix.shape[1], matrix.shape[0], matrix.strides[0], QImage.Format.Format_Grayscale8).copy()
        pixmap = QPixmap.fromImage(image).scaled(264, 264, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.FastTransformation)
        self.qr_label.setPixmap(pixmap)

    def refresh(self) -> None:
        """切换账号、扫码进度和模型查询结果都从控制器重新取快照。"""
        controller = self.controller
        roles = controller.snapshot.get('roles', [])
        selected = controller.snapshot.get('selected_role') or {}
        self.account_label.setText(selected.get('nickname', '未知'))
        self.account_label.setVisible(bool(selected))
        self.heading.setText('游戏档案' if roles else '连接米游社')
        align = Qt.AlignmentFlag.AlignLeft if roles else Qt.AlignmentFlag.AlignHCenter
        self.heading.setAlignment(align)
        self.status_label.setAlignment(align)
        self._buttons.setStretch(0, 0 if roles else 1)
        self.records.setVisible(bool(roles))
        self._top_space.setVisible(not roles and not controller.qr_url)
        self.illustration.setVisible(not roles and not controller.qr_url and not controller.busy)
        self.account_label.setToolTip(f'本地配置编号 {controller.account:02d} · 仅扫码登录')
        self.status_label.setText(controller.status_text)
        idle = controller.state == 'not_logged_in' and not controller.busy
        self.status_label.setVisible(not idle and (controller.busy or controller.state != 'connected'))
        self._set_qr(controller.qr_url)
        self.qr_box.setVisible(bool(controller.qr_url))
        self.instruction.setVisible(idle and not roles and not controller.qr_url)
        self.role_combo.blockSignals(True)
        self.role_combo.clear()
        self.role_combo.addItem('选择与当前账号对应的绝区零角色…', userData='')
        for role in roles:
            self.role_combo.addItem(f'{role["nickname"]} · {role["uid"]} · {role["region_name"]}', userData=role['uid'])
        self.role_combo.setCurrentIndex(max(0, self.role_combo.findData(selected.get('uid', ''))))
        self.role_combo.blockSignals(False)
        self.role_combo.setVisible(bool(roles))
        self.role_combo.setEnabled(not controller.busy and controller.snapshot.get('state') != 'expired')
        self.login_button.setText('重新扫码' if roles or controller.state == 'qr_expired' else '获取二维码')
        self.login_button.setEnabled(not controller.busy)
        self.cancel_button.setVisible(controller.busy)
        self.cancel_button.setEnabled(controller.state != 'cancelling')
        self.refresh_button.setVisible(bool(roles))
        self.refresh_button.setEnabled(not controller.busy and bool(selected) and controller.snapshot.get('state') != 'expired')
        self.logout_button.setVisible(controller.snapshot.get('state') not in {'not_logged_in'})
        self.notes_label.setText(self._notes_text())
        self.notes_label.setVisible(bool(roles) and not controller.notes)
        self.notes_cards.setVisible(bool(roles) and bool(controller.notes))
        self.notes_source.setVisible(bool(roles) and bool(controller.notes))
        observed = (controller.notes.get('observed_at') or '查询时间未知')[:19].replace('T', ' ')
        suffix = ' · 旧快照，等待刷新' if controller.snapshot.get('notes_stale') else ''
        self.notes_source.setText(f'米游社接口快照 · {observed}{suffix}')
        for key, label in self.note_values.items():
            value = controller.notes.get(key)
            bar = self.note_bars[key]
            if isinstance(value, dict):
                label.setText(f'{value["current"]} / {value["maximum"]}')
                maximum = value['maximum']
                bar.setVisible(maximum > 0)
                bar.setValue(max(0, min(100, round(value['current'] / maximum * 100))) if maximum else 0)
            else:
                label.setText('未知')
                bar.hide()
        if controller.notes:
            scratch = {'done': '刮刮卡已刮', 'pending': '刮刮卡未刮'}.get(controller.notes.get('scratch_card'), '刮刮卡未知')
            store = {'revenue_available': '录像店可领收益', 'open': '录像店营业中', 'closed': '录像店未营业'}.get(
                controller.notes.get('video_store'), '录像店未知')
            self.note_values['daily'].setText(f'{scratch}\n{store}')

    def _notes_text(self) -> str:
        notes = self.controller.notes
        if not notes:
            return '选择角色后刷新便笺，查看电量和今日进度。'
        lines = []
        for key, title in (('energy', '电量'), ('engagement', '活跃度'), ('bounty_commission', '悬赏委托'),
                           ('survey_points', '调查点数'), ('weekly_task', '每周任务')):
            value = notes.get(key)
            if value:
                lines.append(f'{title}  {value["current"]} / {value["maximum"]}')
        if notes.get('scratch_card'):
            lines.append('刮刮卡  ' + ('已刮' if notes['scratch_card'] == 'done' else '未刮'))
        if notes.get('video_store'):
            lines.append('录像店  ' + {'revenue_available': '可领取收益', 'open': '营业中', 'closed': '未营业',
                                       'unknown': '状态未知'}.get(notes['video_store'], '状态未知'))
        lines.append(f'米游社接口快照 · {notes.get("observed_at", "查询时间未知")}')
        return '\n'.join(lines)

    def _select_role(self) -> None:
        uid = self.role_combo.currentData()
        if uid:
            self.controller.select_role(uid)

    def hideEvent(self, event: QHideEvent) -> None:
        self.controller.cancel()
        super().hideEvent(event)


class MiyousheDialog(QDialog):
    """聊天与桌宠里的同一个扫码入口，窄屏可滚动。"""

    def __init__(self, controller: MiyousheController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('米游社 · 蕾米埃尔小助手')
        self.setMinimumSize(420, 480)
        self.resize(570, 760)
        self.panel: MiyoushePanel = MiyoushePanel(controller, self)
        self.scroll = scroll = ScrollArea(self)
        scroll.enableTransparentBackground()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.panel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)

    def show_section(self, category: str, pool: str) -> None:
        """总览按来源进入已有档案，切页仅使用本地快照。"""
        records = self.panel.records
        index = records.category.findData(category)
        if index < 0:
            self.scroll.verticalScrollBar().setValue(0)
            return
        with QSignalBlocker(records.category), QSignalBlocker(records.pool):
            records.category.setCurrentIndex(index)
            if category == 'gacha' and (channel := records.pool.findData(pool)) >= 0:
                records.pool.setCurrentIndex(channel)
        records.refresh()
        records.category.setFocus()
        QTimer.singleShot(0, self, self._scroll_to_records)

    def _scroll_to_records(self) -> None:
        if self.isVisible():
            self.scroll.verticalScrollBar().setValue(self.panel.records.y() - 16)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.panel.controller.cancel()
        super().closeEvent(event)
