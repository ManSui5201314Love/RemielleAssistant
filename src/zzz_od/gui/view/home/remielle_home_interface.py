from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QHideEvent, QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    HyperlinkButton,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    ScrollArea,
    SubtitleLabel,
    TitleLabel,
    qconfig,
)

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application_run_record import (
    AppRunRecord,
    AppRunRecordPeriod,
)
from one_dragon.utils.log_utils import log
from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.gui.dialog.pre_flight_check_dialog import (
    PreFlightAction,
    PreFlightCheckDialog,
    check_pre_flight,
)
from zzz_od.gui.services.preparation_navigation import (
    open_preparation_issue,
    selected_issue_index,
)
from zzz_od.gui.widgets.miyoushe_dashboard import MiyousheOverviewCard
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_mascot import RemielleMascot
from zzz_od.gui.widgets.remielle_task_row import RemielleTaskRow
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    RemielleIconBadge,
    SkinTone,
    apply_control_skin,
    apply_primary_skin,
    tone_colors,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.services.miyoushe_controller import MiyousheController


class OverviewStat(QWidget):
    """概览数值与来源说明。"""

    def __init__(self, title: str, parent: QWidget | None = None, *,
                 icon: FluentIcon = FluentIcon.INFO, tone: SkinTone = 'violet') -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        heading = QHBoxLayout()
        caption = self.title = CaptionLabel(title, self)
        caption.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        heading.addWidget(caption, 1)
        heading.addWidget(RemielleIconBadge(icon, self, tone))
        layout.addLayout(heading)
        self.value: SubtitleLabel = SubtitleLabel('未知', self)
        self.value.setTextFormat(Qt.TextFormat.PlainText)
        self.value.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        self.value.setWordWrap(True)
        self.note: CaptionLabel = CaptionLabel('', self)
        self.note.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        self.note.setWordWrap(True)
        layout.addWidget(self.value)
        self.progress: ProgressBar = ProgressBar(self)
        self.progress.setFixedHeight(4)
        self.progress.setCustomBarColor(*tone_colors(tone))
        self.progress.hide()
        layout.addWidget(self.progress)
        layout.addWidget(self.note)
        self.setMinimumWidth(120)


class RemielleHomeInterface(BaseInterface):
    """蕾米埃尔总览；所有操作转交已有页面和运行上下文。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        super().__init__('overview_interface', '总览', FluentIcon.HOME, parent)
        self.ctx: ZContext = ctx
        self.main_window: QWidget | None = parent
        self._wide: bool | None = None
        self._refresh_error: str = ''
        self.miyoushe: MiyousheController | None = None
        self._miyoushe_dialog = None
        self.timer: QTimer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh_status)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = ScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.enableTransparentBackground()
        outer.addWidget(scroll)
        self.view: QWidget = QWidget()
        self.view.setObjectName('remielleOverviewView')
        scroll.setWidget(self.view)
        qconfig.themeChangedFinished.connect(self._refresh_theme)
        self._refresh_theme()
        layout = QVBoxLayout(self.view)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(16)

        heading = QHBoxLayout()
        heading.addWidget(TitleLabel('总览', self.view), 1)
        current_date = datetime.now()
        today = CaptionLabel(f'{current_date.month:02d} 月 {current_date.day:02d} 日', self.view)
        heading.addWidget(today)
        layout.addLayout(heading)

        # 角色档案占主要空间；欢迎区和执行入口放在右侧。
        hero = RemielleCard(self.view, hero=True)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(16, 12, 16, 16)
        hero_row = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(6)
        self.status_label: CaptionLabel = CaptionLabel('正在读取运行状态', hero)
        self.status_label.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        text.addWidget(self.status_label)
        self.greeting: BodyLabel = BodyLabel('', hero)
        self.greeting.setWordWrap(True)
        self.greeting.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        text.addWidget(self.greeting)
        hero_row.addLayout(text, 1)
        self.mascot: RemielleMascot = RemielleMascot(hero, size=90)
        hero_row.addWidget(self.mascot)
        hero_layout.addLayout(hero_row)
        self.start_button: PrimaryPushButton = PrimaryPushButton(text='开始完整运行', parent=hero, icon=FluentIcon.PLAY)
        apply_primary_skin(self.start_button)
        self.start_button.clicked.connect(self._start_one_dragon)
        hero_layout.addWidget(self.start_button)
        links = QHBoxLayout()
        for title, target in [('查看任务', 'tasks_interface'), ('定时计划', 'schedule_interface')]:
            button = PushButton(title, hero)
            button.clicked.connect(lambda checked=False, name=target: self.navigate(name))
            links.addWidget(button)
        hero_layout.addLayout(links)

        self.stats: list[OverviewStat] = [
            OverviewStat(title, self.view, icon=icon, tone=tone) for title, icon, tone in (
                ('当前账号', FluentIcon.PEOPLE, 'rose'),
                ('今日任务', FluentIcon.ACCEPT, 'violet'),
                ('米游社电量', FluentIcon.POWER_BUTTON, 'aqua'),
                ('下次定时', FluentIcon.CALENDAR, 'gold'),
            )
        ]
        self.stats_grid: QGridLayout = QGridLayout()
        self.stats_grid.setSpacing(12)
        self.stats[0].hide()
        self.game_column: QWidget = QWidget(self.view)
        game_layout = QVBoxLayout(self.game_column)
        game_layout.setContentsMargins(0, 0, 0, 0)
        game_layout.setSpacing(20)
        self.miyoushe_card = MiyousheOverviewCard(self.view)
        self.miyoushe_card.openRequested.connect(self._open_miyoushe)
        self.miyoushe_card.notes_row.insertWidget(0, self.stats[2])
        game_layout.addWidget(self.miyoushe_card)
        game_layout.addStretch(1)
        self.plan_card, plan_layout = self._card('即将执行的任务')
        self.weekly_text: CaptionLabel = CaptionLabel('', self.plan_card)
        plan_layout.addWidget(self.weekly_text)
        self.plan_text: BodyLabel = BodyLabel('正在读取任务配置', self.plan_card)
        self.plan_text.setWordWrap(True)
        self.plan_text.setToolTip('任务按任务页的顺序执行，点击任务可以查看详情与设置。')
        plan_layout.addWidget(self.plan_text)
        self.plan_rows: dict[str, RemielleTaskRow] = {}
        self._plan_signature: tuple = ()
        self._plan_rows_layout: QVBoxLayout = QVBoxLayout()
        self._plan_rows_layout.setSpacing(2)
        plan_layout.addLayout(self._plan_rows_layout)
        self.side: QWidget = QWidget(self.view)
        side_layout = QVBoxLayout(self.side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(18)
        side_layout.addWidget(hero)
        self.stats_grid.addWidget(self.stats[1], 0, 0)
        self.stats_grid.addWidget(self.stats[3], 0, 1)
        self.stats_grid.setColumnStretch(0, 1)
        self.stats_grid.setColumnStretch(1, 1)
        side_layout.addLayout(self.stats_grid)
        side_layout.addWidget(self.plan_card)
        last, last_layout = self._card('最近任务记录')
        self.last_text: BodyLabel = BodyLabel('暂无运行记录', last)
        self.last_text.setWordWrap(True)
        last_layout.addWidget(self.last_text)
        side_layout.addWidget(last)
        shortcuts, shortcuts_layout = self._card('快捷入口')
        shortcut_grid = QGridLayout()
        shortcut_grid.setSpacing(8)
        for title, target in [('游戏助手', 'game_assistant_interface'), ('独立应用', 'standalone_interface'),
                              ('体力计划', 'zzz_charge_plan_interface'), ('工具箱', 'tools_interface')]:
            button = PushButton(title, shortcuts)
            button.clicked.connect(lambda checked=False, name=target: self.navigate(name))
            index = shortcut_grid.count()
            shortcut_grid.addWidget(button, index // 2, index % 2)
        shortcuts_layout.addLayout(shortcut_grid)
        side_layout.addWidget(shortcuts)
        checks, checks_layout = self._card('运行前检查')
        self.checks_text: BodyLabel = BodyLabel('正在检查配置', checks)
        self.checks_text.setWordWrap(True)
        checks_layout.addWidget(self.checks_text)
        side_layout.addWidget(checks)
        side_layout.addStretch(1)
        self.bottom: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.bottom.setSpacing(28)
        self.bottom.addWidget(self.game_column, 1, Qt.AlignmentFlag.AlignTop)
        self.bottom.addWidget(self.side, 0)
        layout.addLayout(self.bottom)
        credit = HyperlinkButton('https://www.taptap.cn/moment/829776654774569802?group_id=330333',
                                 '形象素材：绝区零官方表情包', self.view)
        layout.addWidget(credit, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch(1)
        self._apply_layout(1000)
        apply_control_skin(self.view)

    def _card(self, title: str) -> tuple[QWidget, QVBoxLayout]:
        card = QWidget(self.view)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(SubtitleLabel(title, card))
        return card, layout

    def _refresh_theme(self) -> None:
        self.view.setStyleSheet('#remielleOverviewView { background-color: transparent; }')

    def set_miyoushe_controller(self, controller: MiyousheController) -> None:
        """与账号页、聊天和桌宠共用绑定，避免主页维护第二套数据。"""
        if self.miyoushe is not None:
            self.miyoushe.changed.disconnect(self._refresh_miyoushe)
        self.miyoushe = controller
        self.miyoushe_card.set_controller(controller)
        controller.changed.connect(self._refresh_miyoushe)
        self._refresh_miyoushe()

    def _open_miyoushe(self) -> None:
        if self.miyoushe is None:
            self.navigate('accounts_interface')
            return
        from zzz_od.gui.widgets.miyoushe_dialog import MiyousheDialog

        if self._miyoushe_dialog is None:
            self._miyoushe_dialog = MiyousheDialog(self.miyoushe, self)
        self._miyoushe_dialog.show()
        self._miyoushe_dialog.raise_()
        self._miyoushe_dialog.activateWindow()

    def _refresh_miyoushe(self) -> None:
        controller = self.miyoushe
        # 账号切换或解绑时立即清除旧昵称与电量，不借用本地估算填充实时数据。
        self.stats[2].value.setText('未知')
        self.stats[2].note.setText('尚未获取米游社电量')
        self.stats[2].progress.setVisible(False)
        instance = self.ctx.one_dragon_config.current_active_instance
        local_name = instance.name if instance is not None else ''
        self.stats[0].value.setText(local_name if local_name and not local_name.isdecimal() else '未知')
        if controller is None or controller.account != self.ctx.current_instance_idx:
            return
        self.stats[0].value.setText((controller.snapshot.get('selected_role') or {}).get('nickname',
                                   self.stats[0].value.text()))
        if controller.snapshot.get('state') != 'connected':
            return
        notes = controller.notes
        energy = notes.get('energy')
        if energy and energy.get('maximum', 0) > 0:
            self.stats[2].title.setText('米游社电量')
            self.stats[2].value.setText(f'{energy["current"]} / {energy["maximum"]}')
            self.stats[2].progress.setVisible(True)
            self.stats[2].progress.setValue(min(100, round(energy['current'] / energy['maximum'] * 100)))
            observed = (notes.get('observed_at') or '')[:19].replace('T', ' ')
            self.stats[2].note.setText(f'米游社 · {observed}' +
                                      (' · 旧快照，等待刷新' if controller.snapshot.get('dashboard_stale') else ''))

    def on_interface_shown(self) -> None:
        self.refresh_status()
        self.timer.start()

    def on_interface_hidden(self) -> None:
        self.timer.stop()

    def hideEvent(self, event: QHideEvent) -> None:
        self.timer.stop()
        super().hideEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width())

    def _apply_layout(self, width: int) -> None:
        if not hasattr(self, 'bottom'):
            return
        wide = width >= 860
        self.mascot.setVisible(width >= 520)
        if self._wide == wide:
            return
        self._wide = wide
        self.bottom.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        self.side.setMinimumWidth(300 if wide else 0)
        self.side.setMaximumWidth(312 if wide else 16777215)

    def navigate(self, name: str) -> bool:
        stacked = getattr(self.main_window, 'stackedWidget', None)
        if stacked is not None:
            for index in range(stacked.count()):
                target = stacked.widget(index)
                if target.objectName() == name:
                    self.main_window.switchTo(target)
                    return True
        self.show_info_bar('页面暂不可用', '请等待初始化完成后重试。', duration=3000)
        return False

    def _start_one_dragon(self) -> None:
        if not self.ctx.ready_for_application:
            self.show_info_bar('正在初始化', '初始化完成后即可启动任务。', duration=3000)
            return
        if self.ctx.run_context.is_busy:
            self.show_info_bar('已有任务在运行', '请先停止当前任务后再启动。', duration=3000)
            return
        instance_idx = self.ctx.current_instance_idx
        generation = self.ctx.run_context.stop_generation
        try:
            issues = check_pre_flight(self.ctx)
        except Exception as error:
            log.exception('运行前检查失败')
            self.show_info_bar('无法完成运行前检查', str(error), duration=5000)
            return
        if issues:
            dialog = PreFlightCheckDialog([issue[0] for issue in issues], self)
            dialog.cancelButton.setText('暂不运行')
            choice = dialog.exec()
            if (self.ctx.current_instance_idx != instance_idx or self.ctx.run_context.stop_generation != generation
                    or self.ctx.run_context.is_busy):
                self.show_info_bar('运行已取消', '账号或运行状态已改变，请重新检查后启动。')
                return
            selected = selected_issue_index(dialog, len(issues))
            if choice == PreFlightAction.CONFIGURE and selected >= 0:
                message, route, sub_route = issues[selected]
                if not open_preparation_issue(self, self.ctx, ApplicationIssue(
                    'common_prerequisite', message, 'one_dragon', route, sub_route,
                )):
                    self.show_info_bar('配置页暂不可用', '请在设置中处理此缺项。')
            return
        if self.ctx.run_context.is_busy:
            return
        self.ctx.signal.start_onedragon = True
        if not self.navigate('one_dragon_interface'):
            self.ctx.signal.start_onedragon = False

    def refresh_status(self) -> None:
        """只读取记录，不调用会重置任务或电量快照的检查方法。"""
        run = self.ctx.run_context
        hour = datetime.now().hour
        greeting = '早上好' if 5 <= hour < 11 else ('下午好' if 11 <= hour < 18 else '晚上好')
        self.greeting.setText(f'{greeting}，好好市民。')
        instance = self.ctx.one_dragon_config.current_active_instance
        local_name = instance.name if instance is not None else ''
        self.stats[0].value.setText(local_name if local_name and not local_name.isdecimal() else '未知')
        self.stats[0].note.setText('当前配置与任务记录所属账号')
        ready = self.ctx.ready_for_application
        self.status_label.setText(run.run_status_text if ready else '正在初始化应用与任务')
        self.start_button.setEnabled(ready and not run.is_busy)
        errors: list[str] = []
        self.stats[2].value.setText('未知')
        self.stats[2].note.setText('尚未获取米游社电量')
        self.stats[2].progress.hide()
        if ready:
            try:
                errors.extend(self._render_tasks())
            except Exception as error:
                errors.append(f'任务配置：{error}')
                self._set_plan_rows([])
                self.plan_text.setText('任务配置暂不可用，请在「任务」页检查。')
                self.weekly_text.clear()
                self.stats[1].value.setText('不可用')
                self.stats[1].note.setText('无法读取当前账号的任务记录')
                self.stats[1].progress.hide()
                self.last_text.setText('记录暂不可用')
            try:
                issues = check_pre_flight(self.ctx)
                self.checks_text.setText('\n\n'.join(issue[0] for issue in issues) if issues else '基础配置已就绪')
                checker = getattr(run, 'get_application_issues', None)
                if not issues and callable(checker):
                    group = self.ctx.app_group_manager.get_one_dragon_group_config(self.ctx.current_instance_idx)
                    pending = [item.app_name or item.app_id for item in group.app_list
                               if item.enabled and checker(item.app_id, self.ctx.current_instance_idx, 'one_dragon')]
                    if pending:
                        self.checks_text.setText(f'{len(pending)} 项任务待配置：{"、".join(pending)}。\n请在「任务 → 待配置」处理；其余就绪任务仍可运行。')
            except Exception as error:
                errors.append(f'运行前检查：{error}')
                self.checks_text.setText('检查暂不可用，请稍后重试。')
        else:
            self._set_plan_rows([])
            self.plan_text.setText('正在初始化，完成后显示当前账号的任务。')
            self.weekly_text.clear()
            self.last_text.setText('初始化完成后读取最近记录')
            self.checks_text.setText('初始化完成后检查运行配置')
            for index in (1, 2):
                self.stats[index].value.setText('未知')
                self.stats[index].note.setText('正在初始化')
                self.stats[index].progress.hide()
        try:
            controller = getattr(self.main_window, 'schedule_controller', None)
            summary = controller.overview_summary() if controller is not None else {}
            moment = summary.get('next_run')
            self.stats[3].value.setText(moment.strftime('%m-%d %H:%M') if moment else '未安排')
            self.stats[3].note.setText(summary.get('next_name') or '前往「定时计划」管理计划')
        except Exception as error:
            errors.append(f'定时计划：{error}')
            self.stats[3].value.setText('不可用')
            self.stats[3].note.setText('请在「定时计划」页检查配置')
        message = '\n'.join(errors)
        if message and message != self._refresh_error:
            log.warning('总览部分数据暂不可用：%s', message)
        self._refresh_error = message
        if self.miyoushe is not None:
            self.miyoushe.ensure_dashboard()
            self._refresh_miyoushe()
            self.miyoushe_card.refresh()

    def _render_tasks(self) -> list[str]:
        """每日/每周进度统计启用项，最近记录包含已停用的任务。"""
        run = self.ctx.run_context
        group = self.ctx.app_group_manager.get_one_dragon_group_config(self.ctx.current_instance_idx)
        daily_done, daily_total, weekly_done, weekly_total = 0, 0, 0, 0
        rows: list[tuple[str, str, str, int | None]] = []
        errors: list[str] = []
        latest: tuple[float, str, str] | None = None
        statuses = {0: '待运行', 1: '已完成', 2: '失败', 3: '运行中'}
        for item in group.app_list:
            name = item.app_name or item.app_id
            try:
                record = run.get_run_record(item.app_id, self.ctx.current_instance_idx)
                status = record.run_status_under_now if record is not None else None
            except Exception as error:
                errors.append(f'{name}：{error}')
                if item.enabled:
                    rows.append((item.app_id, name, '记录不可用', None))
                continue
            if item.enabled:
                rows.append((item.app_id, name, statuses.get(status, '暂无记录'), status))
            if record is None:
                continue
            if item.enabled and record.record_period == AppRunRecordPeriod.DAILY:
                daily_total += 1
                daily_done += int(status == AppRunRecord.STATUS_SUCCESS)
            elif item.enabled and record.record_period == AppRunRecordPeriod.WEEKLY:
                weekly_total += 1
                weekly_done += int(status == AppRunRecord.STATUS_SUCCESS)
            if record.run_time_float and (latest is None or record.run_time_float > latest[0]):
                latest = (record.run_time_float, name, statuses.get(record.run_status, '未知'))
        self._set_plan_rows(rows)
        self.plan_text.setText('部分任务记录暂不可用' if errors else '' if rows else '尚未启用任务')
        self.plan_text.setVisible(bool(self.plan_text.text()))
        self.weekly_text.setText(f'周常  {weekly_done} / {weekly_total}' if weekly_total else '')
        self.weekly_text.setVisible(bool(weekly_total))
        self.stats[1].value.setText(f'{daily_done} / {daily_total}' if daily_total else '未启用')
        self.stats[1].progress.setVisible(daily_total > 0 and not errors)
        self.stats[1].progress.setValue(round(daily_done / daily_total * 100) if daily_total else 0)
        self.stats[1].note.setText('自动任务记录')
        self.last_text.setText(f'{latest[1]} · {latest[2]}\n{datetime.fromtimestamp(latest[0]):%m-%d %H:%M}'
                               if latest else '暂无运行记录')
        return errors

    def _set_plan_rows(self, rows: list[tuple[str, str, str, int | None]]) -> None:
        signature = tuple(rows)
        if signature == self._plan_signature:
            return
        self._plan_signature = signature
        existing = self.plan_rows.copy()
        self.plan_rows.clear()
        for index, (app_id, name, status, code) in enumerate(rows):
            icon = FluentIcon.ACCEPT if code == AppRunRecord.STATUS_SUCCESS else (
                FluentIcon.CLOSE if code == AppRunRecord.STATUS_FAIL else FluentIcon.PLAY
            )
            button = existing.pop(app_id, None)
            if button is None:
                button = RemielleTaskRow(name, status, icon, self.plan_card)
                button.clicked.connect(lambda checked=False, key=app_id: self._open_task(key))
            else:
                button.update_content(name, status, icon)
            if self._plan_rows_layout.indexOf(button) != index:
                self._plan_rows_layout.insertWidget(index, button)
            self.plan_rows[app_id] = button
        for button in existing.values():
            self._plan_rows_layout.removeWidget(button)
            button.hide()
            button.deleteLater()

    def _open_task(self, app_id: str) -> None:
        if not self.navigate('tasks_interface'):
            return
        target = self.main_window.stackedWidget.currentWidget()
        tasks_page = getattr(target, 'tasks_page', None)
        if tasks_page is not None:
            tasks_page.select_task(app_id)
