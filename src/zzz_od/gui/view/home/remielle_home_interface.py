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
    TransparentTogglePushButton,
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
    apply_entry_skin,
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
        if icon != FluentIcon.POWER_BUTTON:
            heading.addWidget(RemielleIconBadge(icon, self, tone))
        layout.setSpacing(6)
        heading.addWidget(caption, 1)
        layout.addLayout(heading)
        self.value: SubtitleLabel = SubtitleLabel('未知', self)
        self.value.setTextFormat(Qt.TextFormat.PlainText)
        self.value.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        self.value.setWordWrap(True)
        self.note: CaptionLabel = CaptionLabel('', self)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        self.note.setWordWrap(True)
        layout.addWidget(self.value)
        self.progress: ProgressBar = ProgressBar(self, useAni=False)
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
        self._has_profile: bool = False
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
        self.today = CaptionLabel(f'{current_date.month:02d} 月 {current_date.day:02d} 日', self.view)
        heading.addWidget(self.today)
        layout.addLayout(heading)

        # 角色档案占主要空间；欢迎区和执行入口放在右侧。
        hero = RemielleCard(self.view)
        hero.setMinimumHeight(216)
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
        self.mascot: RemielleMascot = RemielleMascot(hero, size=88)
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
        self.miyoushe_card.recordsRequested.connect(self._open_miyoushe)
        self.miyoushe_card.notes_row.insertWidget(0, self.stats[2], 1)
        self.stats[2].hide()
        game_layout.addWidget(self.miyoushe_card)
        self.pending_only = TransparentTogglePushButton(FluentIcon.FILTER, '只看未完成', self.view)
        self.pending_only.setEnabled(False)
        self.plan_card, plan_layout = self._card('任务清单', self.pending_only)
        self.pending_only.setAccessibleName('只看未完成的任务')
        self.pending_only.setToolTip('仅筛选总览中的任务，不改变运行顺序和启用状态')
        self.pending_only.toggled.connect(self._filter_plan_rows)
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
        self.filtered_empty = CaptionLabel('已启用的任务都已完成', self.plan_card)
        self.filtered_empty.hide()
        plan_layout.addWidget(self.filtered_empty)
        self.side: QWidget = QWidget(self.view)
        side_layout = QVBoxLayout(self.side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(14)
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
        shortcuts, shortcuts_layout = self._card('快捷入口')
        self.shortcut_grid = QGridLayout()
        self.shortcut_grid.setSpacing(10)
        self.shortcut_buttons: list[PushButton] = []
        self._shortcut_columns: int = 0
        for title, target, icon in [('游戏助手', 'game_assistant_interface', FluentIcon.GAME),
                                    ('独立应用', 'standalone_interface', FluentIcon.APPLICATION),
                                    ('体力计划', 'zzz_charge_plan_interface', FluentIcon.POWER_BUTTON),
                                    ('工具箱', 'tools_interface', FluentIcon.TILES)]:
            button = PushButton(icon, title, shortcuts)
            button.setMinimumHeight(44)
            apply_entry_skin(button)
            button.clicked.connect(lambda checked=False, name=target: self.navigate(name))
            self.shortcut_buttons.append(button)
        shortcuts_layout.addLayout(self.shortcut_grid)
        game_layout.addWidget(shortcuts)
        game_layout.addStretch(1)
        self._checks_account: int | None = None
        self.configure_button: PushButton = PushButton('前往配置', self.view)
        self.configure_button.hide()
        self.configure_button.clicked.connect(self._configure_missing)
        checks, checks_layout = self._card('运行前检查', self.configure_button)
        self.checks_text: BodyLabel = BodyLabel('正在检查配置', checks)
        for label in (self.status_label, self.plan_text, self.last_text, self.checks_text):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.checks_text.setWordWrap(True)
        checks_layout.addWidget(self.checks_text)
        self.local_status = QWidget(self.side)
        local_layout = QVBoxLayout(self.local_status)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(14)
        local_layout.addWidget(checks)
        local_layout.addWidget(last)
        side_layout.addWidget(self.local_status)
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

    def _card(self, title: str, action: QWidget | None = None) -> tuple[QWidget, QVBoxLayout]:
        card = QWidget(self.view)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 8, 0, 0)
        heading = QHBoxLayout()
        heading.addWidget(SubtitleLabel(title, card), 1)
        if action is not None:
            heading.addWidget(action)
        layout.addLayout(heading)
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

    def _open_miyoushe(self, category: str = '', pool: str = '') -> None:
        if self.miyoushe is None:
            self.navigate('app_accounts_interface')
            return
        from zzz_od.gui.widgets.miyoushe_dialog import MiyousheDialog

        if self.miyoushe.account != self.ctx.current_instance_idx:
            self.show_info_bar('账号切换中', '请在切换完成后重试。', duration=2000)
            return
        if self._miyoushe_dialog is None:
            self._miyoushe_dialog = MiyousheDialog(self.miyoushe, self)
        self._miyoushe_dialog.show()
        self._miyoushe_dialog.show_section(category, pool)
        self._miyoushe_dialog.raise_()
        self._miyoushe_dialog.activateWindow()

    def _refresh_miyoushe(self) -> None:
        controller = self.miyoushe
        # 账号切换或解绑时立即清除旧昵称与电量，不借用本地估算填充实时数据。
        instance = self.ctx.one_dragon_config.current_active_instance
        local_name = instance.name if instance is not None else ''
        name = local_name if local_name and not local_name.isdecimal() else '未知'
        self.miyoushe_card.set_account_name(name, self.ctx.current_instance_idx)
        matching = controller is not None and controller.account == self.ctx.current_instance_idx
        snapshot = controller.snapshot if matching else {}
        self.stats[0].value.setText((snapshot.get('selected_role') or {}).get('nickname') or name)
        connected = snapshot.get('state') == 'connected'
        self._has_profile = connected or bool(matching and controller.dashboard.get('sections'))
        self._place_local_status()
        self.stats[2].setVisible(connected)
        notes = controller.notes if connected and controller is not None else {}
        energy = notes.get('energy')
        if not energy or energy.get('maximum', 0) <= 0:
            self.stats[2].value.setText('未知')
            self.stats[2].note.setText('尚未获取米游社电量')
            self.stats[2].note.setToolTip('')
            self.stats[2].progress.setValue(0)
            self.stats[2].progress.hide()
            return
        self.stats[2].title.setText('电量')
        self.stats[2].value.setText(f'{energy["current"]} / {energy["maximum"]}')
        self.stats[2].progress.show()
        self.stats[2].progress.setValue(min(100, round(energy['current'] / energy['maximum'] * 100)))
        observed = (notes.get('observed_at') or '')[:19].replace('T', ' ')
        self.stats[2].note.setText('米游社' + (f' · {observed[11:16]}' if len(observed) >= 16 else '') +
                                  (' · 旧快照' if snapshot.get('notes_stale') else ''))
        self.stats[2].note.setToolTip(observed)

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
        columns = 4 if width >= 975 or 575 <= width < 860 else 2
        if self._shortcut_columns != columns:
            self._shortcut_columns = columns
            for index, button in enumerate(self.shortcut_buttons):
                self.shortcut_grid.addWidget(button, index // columns, index % columns)
        self.mascot.setVisible(width >= 520)
        if self._wide == wide:
            return
        self._wide = wide
        self.bottom.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        self.side.setMinimumWidth(300 if wide else 0)
        self.side.setMaximumWidth(312 if wide else 16777215)
        self._place_local_status()

    def _place_local_status(self) -> None:
        """未连接时把本地信息放到空出的档案栏，窄窗仍优先显示启动操作。"""
        column = self.game_column if self._wide and not self._has_profile else self.side
        if self.local_status.parentWidget() is not column:
            layout = column.layout()
            layout.insertWidget(layout.count() - 1, self.local_status)
            self.local_status.show()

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

    def _read_preparation(self) -> tuple[str, list[tuple[str, ApplicationIssue]]]:
        """公共配置缺失时只显示一次，不把同一个游戏路径重复到每项任务。"""
        common = check_pre_flight(self.ctx)
        if common:
            return '\n'.join(row[0] for row in common), [
                (text, ApplicationIssue('common_prerequisite', text, 'one_dragon', route, sub))
                for text, route, sub in common
            ]
        account = self.ctx.current_instance_idx
        checker = getattr(self.ctx.run_context, 'get_application_issues', None)
        pending: list[str] = []
        rows: list[tuple[str, ApplicationIssue]] = []
        if callable(checker):
            group = self.ctx.app_group_manager.get_one_dragon_group_config(account)
            for item in group.app_list:
                if not item.enabled:
                    continue
                issues = checker(item.app_id, account, 'one_dragon')
                if issues:
                    name = item.app_name or item.app_id
                    pending.append(name)
                    rows.extend((f'{name}：{issue.message}', issue) for issue in issues)
        if pending:
            return f'{len(pending)} 项任务待配置：{"、".join(pending)}', rows
        return '基础配置已就绪', []

    def _configure_missing(self) -> None:
        """重新核对缺项；这里只打开配置，不触发启动或跳过。"""
        run = self.ctx.run_context
        account = self.ctx.current_instance_idx
        if run.is_busy or not self.ctx.ready_for_application or account != self._checks_account:
            return
        generation = run.stop_generation
        try:
            summary, rows = self._read_preparation()
        except Exception:
            log.exception('总览重新检查配置失败')
            self.checks_text.setText('检查暂不可用，请稍后重试。')
            self.configure_button.hide()
            return
        self.checks_text.setText(summary)
        self.configure_button.setVisible(bool(rows))
        if not rows:
            return
        index = 0
        if len(rows) > 1:
            dialog = PreFlightCheckDialog([label for label, _ in rows], self.window())
            dialog.cancelButton.setText('关闭')
            if dialog.exec() != PreFlightAction.CONFIGURE:
                return
            index = selected_issue_index(dialog, len(rows))
        if (index < 0 or self.ctx.current_instance_idx != account or run.is_busy
                or run.stop_generation != generation or not self.ctx.ready_for_application):
            self.show_info_bar('操作已取消', '账号或运行状态已改变，请重新检查缺项。')
            return
        if not open_preparation_issue(self, self.ctx, rows[index][1]):
            self.show_info_bar('配置页暂不可用', '请在任务或资源管理中处理此缺项。')

    def refresh_status(self) -> None:
        """只读取记录，不调用会重置任务或电量快照的检查方法。"""
        run = self.ctx.run_context
        current = datetime.now()
        self.today.setText(f'{current.month:02d} 月 {current.day:02d} 日')
        hour = current.hour
        greeting = '早上好' if 5 <= hour < 11 else ('下午好' if 11 <= hour < 18 else '晚上好')
        self.greeting.setText(f'{greeting}，好好市民')
        self.stats[0].note.setText('当前配置与任务记录所属账号')
        ready = self.ctx.ready_for_application
        self.status_label.setText(run.run_status_text if ready else '正在初始化应用与任务')
        self.start_button.setEnabled(ready and not run.is_busy)
        self._checks_account = None
        errors: list[str] = []
        if self.miyoushe is None:
            self._refresh_miyoushe()
        if ready:
            try:
                errors.extend(self._render_tasks())
            except Exception as error:
                errors.append(f'任务配置：{error}')
                self._set_plan_rows([])
                self.plan_text.setText('任务配置暂不可用，请在「任务」页检查。')
                self.plan_text.show()
                self.weekly_text.clear()
                self.stats[1].value.setText('不可用')
                self.stats[1].note.setText('无法读取当前账号的任务记录')
                self.stats[1].progress.hide()
                self.last_text.setText('记录暂不可用')
            try:
                preparation, missing = self._read_preparation()
                self.checks_text.setText(preparation)
                if missing:
                    self._checks_account = self.ctx.current_instance_idx
            except Exception as error:
                errors.append(f'运行前检查：{error}')
                self.checks_text.setText('检查暂不可用，请稍后重试。')
        else:
            self._set_plan_rows([])
            self.plan_text.setText('正在初始化，完成后显示当前账号的任务。')
            self.plan_text.show()
            self.weekly_text.clear()
            self.last_text.setText('初始化完成后读取最近记录')
            self.checks_text.setText('初始化完成后检查运行配置')
            for index in (1, 2):
                self.stats[index].value.setText('未知')
                self.stats[index].note.setText('正在初始化')
                self.stats[index].progress.hide()
        self.configure_button.setVisible(self._checks_account is not None)
        self.configure_button.setEnabled(ready and not run.is_busy)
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
        self.stats[1].note.setText(f'还有 {daily_total - daily_done} 项' if daily_done < daily_total else
                                   '日常已完成' if daily_total and not errors else '自动任务记录')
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
        self._filter_plan_rows()

    def _filter_plan_rows(self) -> None:
        """按真实记录原位筛选，保留列表顺序和可点击控件。"""
        filtered = self.pending_only.isChecked()
        self.pending_only.setEnabled(bool(self._plan_signature))
        visible = 0
        for app_id, _, _, code in self._plan_signature:
            show = not filtered or code != AppRunRecord.STATUS_SUCCESS
            self.plan_rows[app_id].setVisible(show)
            visible += int(show)
        self.filtered_empty.setVisible(bool(self._plan_signature) and not visible)

    def _open_task(self, app_id: str) -> None:
        if not self.navigate('tasks_interface'):
            return
        target = self.main_window.stackedWidget.currentWidget()
        tasks_page = getattr(target, 'tasks_page', None)
        if tasks_page is not None:
            tasks_page.select_task(app_id)
