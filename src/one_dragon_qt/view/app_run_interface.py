import contextlib

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    FluentIcon,
    FluentIconBase,
    PrimaryPushButton,
    PushButton,
    SubtitleLabel,
)

from one_dragon.base.operation.application import application_const
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContext,
    ApplicationRunContextStateEventEnum,
    ApplicationRunResult,
)
from one_dragon.base.operation.application.application_run_state import RunMonitorFrame
from one_dragon.base.operation.context_event_bus import ContextEventItem
from one_dragon.base.operation.one_dragon_context import (
    ContextKeyboardEventEnum,
    OneDragonContext,
)
from one_dragon.utils.i18_utils import gt
from one_dragon.utils.log_utils import log
from one_dragon_qt.widgets.fast_scroll_area import FastScrollArea
from one_dragon_qt.widgets.log_display_card import LogDisplayCard
from one_dragon_qt.widgets.vertical_scroll_interface import VerticalScrollInterface


class AppRunner(QThread):
    state_changed = Signal()

    def __init__(self, ctx: OneDragonContext):
        QThread.__init__(self)
        self.ctx: OneDragonContext = ctx
        self.app_id: str = ''
        self.run_result: ApplicationRunResult | None = None

    def run(self):
        """
        运行 最后发送结束信号
        :return:
        """
        self.ctx.run_context.event_bus.listen_event(
            ApplicationRunContextStateEventEnum.START, self._on_state_changed
        )
        self.ctx.run_context.event_bus.listen_event(
            ApplicationRunContextStateEventEnum.PAUSE, self._on_state_changed
        )
        self.ctx.run_context.event_bus.listen_event(
            ApplicationRunContextStateEventEnum.STOP, self._on_state_changed
        )
        self.ctx.run_context.event_bus.listen_event(
            ApplicationRunContextStateEventEnum.RESUME, self._on_state_changed
        )

        self.run_result = self.ctx.run_context.run_application(
            app_id=self.app_id,
            instance_idx=self.ctx.current_instance_idx,
            group_id=application_const.DEFAULT_GROUP_ID,
        )

        self.ctx.run_context.event_bus.unlisten_all_event(self)

    def _on_state_changed(self, ignored) -> None:
        """
        运行状态改变
        :return:
        """
        self.state_changed.emit()


class AppRunInterface(VerticalScrollInterface):
    _global_state_changed = Signal()
    _key_pressed = Signal(object)

    def __init__(
        self,
        ctx: OneDragonContext,
        app_id: str,
        object_name: str,
        nav_text_cn: str,
        nav_icon: FluentIconBase | QIcon | str = '',
        parent=None,
    ):
        VerticalScrollInterface.__init__(
            self,
            content_widget=None,
            object_name=object_name,
            nav_text_cn=nav_text_cn,
            nav_icon=nav_icon,
            parent=parent,
        )
        self.ctx: OneDragonContext = ctx
        self.app_id: str = app_id
        self._run_page_active: bool = False
        self._log_mode: str | None = None
        self._global_state_changed.connect(
            self._refresh_visible_state, Qt.ConnectionType.QueuedConnection
        )
        self._key_pressed.connect(
            self._handle_key_press, Qt.ConnectionType.QueuedConnection
        )
        # 取得运行权到 START 之间没有事件，补查初始化和收尾期间的 busy。
        self._busy_timer: QTimer = QTimer(self)
        self._busy_timer.setInterval(250)
        self._busy_timer.timeout.connect(self._refresh_visible_state)

    def get_content_widget(self) -> QWidget:
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        widget_at_top = self.get_widget_at_top()
        if widget_at_top is not None:
            content_layout.addWidget(widget_at_top)

        self.state_text = SubtitleLabel()
        self.state_text.setText(
            f'{gt("当前状态")} {self.ctx.run_context.run_status_text}'
        )
        self.state_text.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        content_layout.addWidget(self.state_text)

        # 按钮行
        btn_row_widget = QWidget()
        btn_row_layout = QHBoxLayout(btn_row_widget)
        btn_row_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.addWidget(btn_row_widget)

        self.start_btn = PrimaryPushButton(
            text=f'{gt("开始")} {self.ctx.key_start_running.upper()}',
            icon=FluentIcon.PLAY,
        )
        self.start_btn.clicked.connect(self._on_start_clicked)
        btn_row_layout.addWidget(self.start_btn)

        self.stop_btn = PushButton(
            text=f'{gt("停止")} {self.ctx.key_stop_running.upper()}',
            icon=FluentIcon.CLOSE,
        )
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        btn_row_layout.addWidget(self.stop_btn)

        self.log_card = LogDisplayCard()
        content_layout.addWidget(self.log_card)

        self.app_runner = AppRunner(self.ctx)
        self.app_runner.finished.connect(self._refresh_visible_state)

        widget_at_bottom = self.get_widget_at_bottom()
        if widget_at_bottom is not None:
            content_layout.addWidget(widget_at_bottom)

        content_layout.setStretch(content_layout.count() - 1, 1)

        return content_widget

    def get_widget_at_top(self) -> QWidget | None:
        pass

    def get_widget_at_bottom(self) -> QWidget | None:
        pass

    def on_interface_shown(self) -> None:
        VerticalScrollInterface.on_interface_shown(self)
        self._run_page_active = True
        self.ctx.listen_event(ContextKeyboardEventEnum.PRESS.value, self._on_key_press)
        for event in ApplicationRunContextStateEventEnum:
            self.ctx.run_context.event_bus.listen_event(
                event, self._on_global_state_changed
            )
        self._busy_timer.start()
        self.on_context_state_changed()

    def on_interface_hidden(self) -> None:
        VerticalScrollInterface.on_interface_hidden(self)
        self._run_page_active = False
        self._busy_timer.stop()
        self.ctx.unlisten_all_event(self)
        self.ctx.run_context.event_bus.unlisten_all_event(self)
        if self._init:
            self.log_card.stop()
        self._log_mode = None

    def _on_global_state_changed(self, event: ContextEventItem) -> None:
        """事件总线工作线程只发信号，不触碰控件。"""
        with contextlib.suppress(RuntimeError):
            self._global_state_changed.emit()

    def _refresh_visible_state(self) -> None:
        """丢弃隐藏后已经入队的事件。"""
        if self._run_page_active:
            self.on_context_state_changed()

    def _on_key_press(self, event: ContextEventItem) -> None:
        """
        按键监听
        """
        with contextlib.suppress(RuntimeError):
            self._key_pressed.emit(event)

    def _handle_key_press(self, event: ContextEventItem) -> None:
        """键盘事件回到 GUI 线程后才能显示忙碌反馈。"""
        if not self._run_page_active:
            return
        key: str = event.data
        if key == self.ctx.key_start_running and self.ctx.run_context.is_context_stop:
            self._on_start_clicked()

    def run_app(self) -> None:
        """
        运行应用
        """
        if not self._can_start_application():
            return
        self.app_runner.app_id = self.app_id
        self.app_runner.start()

    def _can_start_application(self) -> bool:
        """所有页面启动入口共享全局运行权检查。"""
        if self.ctx.run_context.is_busy or self.app_runner.isRunning():
            log.warning('已有任务正在初始化、运行或收尾，无法重复启动')
            self.show_info_bar(
                '暂时无法启动', '已有任务正在初始化、运行或收尾，请先停止或等待结束。'
            )
            self.on_context_state_changed()
            return False
        return True

    def on_context_state_changed(self) -> None:
        """
        按运行状态更新显示
        :return:
        """
        if not self._run_page_active:
            return
        self._sync_run_controls(self.ctx.run_context)

    def _sync_run_controls(self, run: ApplicationRunContext | RunMonitorFrame, *, show_status: bool = True) -> None:
        """运行页可传入同一帧，其他工具保留原有上下文刷新方式。"""
        if run.is_context_running:
            text = gt('暂停')
            icon = FluentIcon.PAUSE
            mode = 'running'
        elif run.is_context_pause:
            text = gt('继续')
            icon = FluentIcon.PLAY
            mode = 'paused'
        else:
            text = gt('开始')
            icon = FluentIcon.PLAY
            mode = 'running' if run.is_busy else 'stopped'

        if mode != self._log_mode:
            if mode == 'running':
                self.log_card.start()
            elif mode == 'paused':
                self.log_card.pause()
            else:
                self.log_card.stop()
            self._log_mode = mode

        label = f'{text} {self.ctx.key_start_running.upper()}'
        if self.start_btn.text() != label:
            self.start_btn.setText(label)
            self.start_btn.setIcon(icon)
        self.start_btn.setEnabled(not run.is_context_stop or not run.is_busy)
        self.stop_btn.setEnabled(run.is_busy)
        if not show_status:
            return
        status = (
            gt('正在初始化或结束，请稍候')
            if run.is_context_stop and run.is_busy
            else run.run_status_text
        )
        self.state_text.setText(f'{gt("当前状态")} {status}')

    def _on_start_clicked(self) -> None:
        if self.ctx.run_context.is_context_stop:
            self.run_app()
        elif (
            self.ctx.run_context.is_context_running
            or self.ctx.run_context.is_context_pause
        ):
            self.ctx.run_context.switch_context_pause_and_run()

    def _on_stop_clicked(self) -> None:
        self.ctx.run_context.stop_running()


class SplitAppRunInterface(AppRunInterface):
    """左右分栏的 AppRunInterface。

    左侧为可滚动的自定义内容，右侧由 AppRunInterface.get_content_widget() 生成
    运行控件（状态文字 / 启停按钮 / 日志卡 / AppRunner）。

    子类需实现 ``get_left_widget()`` 返回左侧内容控件。
    可选覆盖 ``get_widget_at_top()`` 为右侧运行控件区上方增加卡片。
    """

    def __init__(
        self,
        ctx: OneDragonContext,
        app_id: str,
        object_name: str,
        nav_text_cn: str,
        nav_icon: FluentIconBase | QIcon | str = '',
        parent: QWidget | None = None,
        left_stretch: int = 1,
        right_stretch: int = 1,
    ):
        AppRunInterface.__init__(
            self,
            ctx=ctx,
            app_id=app_id,
            object_name=object_name,
            nav_text_cn=nav_text_cn,
            nav_icon=nav_icon,
            parent=parent,
        )
        self._left_stretch = left_stretch
        self._right_stretch = right_stretch

    def _init_layout(self) -> None:
        if self._init:
            return
        self._init = True

        outer_layout = QHBoxLayout(self)
        outer_layout.setContentsMargins(11, 11, 11, 0)
        outer_layout.setSpacing(10)

        # 左侧：滚动区域（无底边距）
        scroll_area = FastScrollArea(orient=Qt.Orientation.Vertical)
        left_widget = self.get_left_widget()
        left_widget.setStyleSheet('QWidget { background-color: transparent; }')
        scroll_area.setWidget(left_widget)
        outer_layout.addWidget(scroll_area, stretch=self._left_stretch)

        # 右侧：运行控件（由 AppRunInterface.get_content_widget 创建）
        right_widget = self.get_content_widget()
        right_widget.layout().setContentsMargins(0, 0, 0, 11)
        outer_layout.addWidget(right_widget, stretch=self._right_stretch)

    def get_left_widget(self) -> QWidget:
        """返回左侧内容控件，由子类实现。"""
        raise NotImplementedError
