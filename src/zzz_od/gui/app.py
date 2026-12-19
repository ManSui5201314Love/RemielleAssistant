try:
    import sys

    from PySide6.QtCore import QPoint, Qt, QThread, QTimer, Signal
    from PySide6.QtGui import QCloseEvent, QResizeEvent
    from PySide6.QtWidgets import QApplication
    from qfluentwidgets import (
        NavigationItemPosition,
        Theme,
        setTheme,
    )

    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    from one_dragon.base.operation.one_dragon_context import ContextInstanceEventEnum
    from one_dragon.utils import app_utils, os_utils
    from one_dragon.utils.i18_utils import gt
    from one_dragon_qt.overlay.overlay_manager import OverlayManager
    from one_dragon_qt.services.styles_manager import OdQtStyleSheet
    from one_dragon_qt.view.context_event_signal import ContextEventSignal
    from one_dragon_qt.widgets.base_interface import BaseInterface
    from one_dragon_qt.widgets.page_stack_wrapper import PageStackWrapper
    from one_dragon_qt.widgets.pivot_navi_interface import PivotNavigatorInterface
    from one_dragon_qt.windows.main_app_window_base import MainAppWindowBase
    from one_dragon_qt.windows.window import PhosTitleBar
    from zzz_od.branding import APP_ICON, APP_TITLE, APP_VERSION
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.desktop_pet import DesktopPetManager
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    from zzz_od.gui.services.update_controller import UpdateController
    from zzz_od.gui.system_tray import ApplicationTray
    from zzz_od.gui.widgets.remielle_background import install_remielle_background
    from zzz_od.gui.widgets.remielle_navigation import RemielleNavigationInterface

    _init_error = None


    class CtxInitRunner(QThread):
        finished = Signal()

        def __init__(self, ctx: ZContext, window: MainAppWindowBase, parent=None):
            super().__init__(parent)
            self.ctx = ctx
            self._window = window

        def run(self):
            self.ctx.init()
            self._window.on_ctx_ready()
            self.finished.emit()


    class CheckVersionRunner(QThread):

        get = Signal(tuple)

        def __init__(self, ctx: ZContext, parent=None):
            super().__init__(parent)
            self.ctx = ctx

        def run(self):
            if not self.ctx.project_config.launcher_update_enabled:
                # 完整发行包没有外置启动器和 Git 工作树，产品版本由自身维护。
                code_version = '' if os_utils.run_in_exe() else self.ctx.git_service.get_current_version()
                self.get.emit((APP_VERSION, code_version, '独立版' if os_utils.run_in_exe() else '源码'))
                return
            launcher_version = app_utils.get_launcher_version()
            code_version = self.ctx.git_service.get_current_version()

            # 区分启动器类型：集成启动器（exe 打包运行）与源码启动器
            launch_tag = '集成' if os_utils.run_in_exe() else '源码'

            versions = (launcher_version, code_version, launch_tag)
            self.get.emit(versions)

    # 定义应用程序的主窗口类
    class AppWindow(MainAppWindowBase):
        titleBar: PhosTitleBar
        context_ready = Signal()

        def __init__(self, ctx: ZContext, parent=None):
            """初始化主窗口类，设置窗口标题和图标"""
            self.ctx: ZContext = ctx
            self._auxiliary_routes: set[str] = set()

            # 记录应用启动时间
            import time
            self._app_start_time = time.time()

            MainAppWindowBase.__init__(
                self,
                ctx=ctx,
                win_title=APP_TITLE,
                project_config=ctx.project_config,
                app_icon=APP_ICON,
                parent=parent,
            )
            self._context_event_signal: ContextEventSignal = ContextEventSignal()
            self._context_event_signal.instance_changed.connect(self._on_instance_active_signal)
            self.ctx.listen_event(ContextInstanceEventEnum.instance_active.value, self._on_instance_active_event)
            self.context_ready.connect(self._on_context_ready_signal)

            self._check_version_runner = CheckVersionRunner(self.ctx)
            self._check_version_runner.get.connect(self._update_version)

            self.update_controller = UpdateController(self.ctx, self)
            self.update_controller.notice.connect(
                lambda title, message: self.overview_interface.show_info_bar(title, message, duration=6500)
            )
            self.update_controller.state_changed.connect(self.tools_interface.set_update_status)
            self.desktop_pet_manager = DesktopPetManager(self)
            models = self.desktop_pet_manager.models
            home = self.overview_interface
            models.notice.connect(lambda text: home.show_info_bar('蕾米埃尔', text, duration=5000))
            models.attach('home', home.stage, home.mascot)
            home.look_button.clicked.connect(lambda: models.menu(
                'home', home.look_button, home.look_button.mapToGlobal(home.look_button.rect().bottomLeft())))
            home.look_button.show()
            self.pet_chat_window: PetChatWindow | None = None
            self.desktop_pet_manager.return_to_assistant.connect(self._show_assistant)
            self.desktop_pet_manager.talk_requested.connect(self._open_pet_chat)
            self.desktop_pet_manager.errorOccurred.connect(
                lambda message: self.overview_interface.show_info_bar('桌宠设置未保存', message, duration=8000)
            )
            for mascot in (self.overview_interface.mascot, self.tools_interface.mascot):
                mascot.desktopPetRequested.connect(
                    lambda x, y, pose: self.desktop_pet_manager.show_pet(QPoint(x, y), pose)
                )
            self.desktop_pet_manager.restore()
            self.tray: ApplicationTray = ApplicationTray(self)
            self.tray.chat_requested.connect(self._open_pet_chat)
            self.tray.pet_requested.connect(self.desktop_pet_manager.show_pet)
            self.tray.quit_requested.connect(self._request_exit)

            # 延迟发送应用启动事件，等待窗口完全显示
            self._launch_timer = QTimer()
            self._launch_timer.setSingleShot(True)
            self._launch_timer.timeout.connect(self._after_app_launch)
            self._launch_timer.start(2000)  # 2秒后发送，确保UI完全渲染

            self.overlay_manager = OverlayManager.create(self.ctx, parent=self)
            if self.overlay_manager is not None:
                self.overlay_manager.start()

        # 继承初始化函数
        def init_window(self):
            self.stackedWidget.set_current_page_size_enabled(True)
            old_navigation = self.navigationInterface
            self.navigationInterface = RemielleNavigationInterface(self.ctx, self)
            self.hBoxLayout.replaceWidget(old_navigation, self.navigationInterface)
            old_navigation.hide()
            old_navigation.setParent(None)
            old_navigation.deleteLater()

            # 初始化位置
            screen = QApplication.primaryScreen()
            geometry = screen.availableGeometry()
            w, h = geometry.width(), geometry.height()
            self.resize(min(1280, w - 40), min(840, h - 40))
            self.move(w // 2 - self.width() // 2, h // 2 - self.height() // 2)

            # 设置配置ID
            self.setObjectName("PhosWindow")
            self.navigationInterface.setObjectName("NavigationInterface")
            self.stackedWidget.setObjectName("StackedWidget")
            self.titleBar.setObjectName("TitleBar")

            # 布局样式调整
            self.hBoxLayout.setContentsMargins(0, 0, 0, 0)
            self.navigationInterface.setContentsMargins(0, 0, 0, 0)

            # 配置样式
            OdQtStyleSheet.STACKED_WIDGET.apply(self.stackedWidget)
            OdQtStyleSheet.AREA_WIDGET.apply(self.areaWidget)
            OdQtStyleSheet.TITLE_BAR.apply(self.titleBar)
            self.background = install_remielle_background(self)
            self.navigationInterface.attach_titlebar(self.titleBar)

        def resizeEvent(self, event: QResizeEvent) -> None:
            """标题栏跟随展开的侧栏，避免与账号、搜索区域重叠。"""
            super().resizeEvent(event)
            # 无边框窗口初始化时就会先触发一次 resize，那时 init_window 还没跑，
            # 侧栏和标题栏都还不存在，这里要能安全地跳过。
            navigation = getattr(self, 'navigationInterface', None)
            title_bar = getattr(self, 'titleBar', None)
            if navigation is None or title_bar is None:
                return
            width = 0 if navigation.isHidden() else navigation.width()
            title_bar.setGeometry(width, 0, self.width() - width, 32)

        def create_sub_interface(self):
            """创建和添加各个子界面"""
            super().create_sub_interface()

            from zzz_od.gui.services.schedule_controller import ScheduleController
            self.schedule_controller = ScheduleController(self.ctx, self)

            # 主页
            from zzz_od.gui.view.home.remielle_home_interface import (
                RemielleHomeInterface,
            )
            self.overview_interface = RemielleHomeInterface(self.ctx, parent=self)
            self.add_sub_interface(self.overview_interface)
            self.background.set_motion_enabled(self.ctx.custom_config.dynamic_gradient is True)
            self.background.bind_stage(self.overview_interface.stage)

            from zzz_od.gui.services.chat_controller import ChatController
            from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface

            self.chat_controller = ChatController(self.ctx, self.schedule_controller, self)
            self.overview_interface.set_miyoushe_controller(self.chat_controller.miyoushe)
            self.navigationInterface.set_miyoushe_controller(self.chat_controller.miyoushe)
            self.chat_interface = RemielleChatInterface(self.chat_controller, self)
            self.chat_controller.task_actions.open_settings = self._open_chat_task_settings

            from zzz_od.gui.view.tasks.remielle_tasks_navigator import (
                RemielleTasksNavigator,
            )
            self.tasks_interface = RemielleTasksNavigator(self.ctx, parent=self)
            self.add_sub_interface(self.tasks_interface)

            from zzz_od.gui.view.one_dragon.remielle_run_interface import (
                RemielleRunNavigator,
            )
            self.run_interface = RemielleRunNavigator(self.ctx, parent=self)
            self.add_sub_interface(self.run_interface)

            from zzz_od.gui.view.schedule.schedule_interface import ScheduleInterface
            self.schedule_interface = ScheduleInterface(self.ctx, self.schedule_controller, parent=self)
            self.add_sub_interface(self.schedule_interface)

            from zzz_od.gui.view.remielle_tools_interface import RemielleToolsInterface
            self.tools_interface = RemielleToolsInterface(self.ctx, parent=self)
            self.add_sub_interface(self.tools_interface)
            self.add_sub_interface(self.chat_interface)

            # 游戏助手
            from zzz_od.gui.view.game_assistant.game_assistant_interface import (
                GameAssistantInterface,
            )
            self._add_auxiliary_interface(GameAssistantInterface(self.ctx, parent=self))

            # 应用运行
            from zzz_od.gui.view.standalone.zzz_standalone_app_interface import (
                ZStandaloneAppInterface,
            )
            self._add_auxiliary_interface(ZStandaloneAppInterface(self.ctx, parent=self))

            from zzz_od.gui.view.one_dragon.charge_plan_interface import (
                ChargePlanInterface,
            )
            from zzz_od.gui.view.one_dragon.mouse_sensitivity_checker_interface import (
                MouseSensitivityCheckerInterface,
            )
            from zzz_od.gui.view.one_dragon.predefined_team_interface import (
                PredefinedTeamInterface,
            )
            self._add_auxiliary_interface(ChargePlanInterface(self.ctx))
            self._add_auxiliary_interface(PredefinedTeamInterface(self.ctx))
            self._add_auxiliary_interface(MouseSensitivityCheckerInterface(self.ctx))

            # 画中画
            from one_dragon_qt.widgets.pip_button import PipButton
            self.pip_btn = PipButton(self.ctx, parent=self)
            self.pip_btn.hide()

            # 点赞
            from one_dragon_qt.view.like_interface import LikeInterface
            self._add_auxiliary_interface(LikeInterface(self.ctx, parent=self))

            # 开发工具
            from zzz_od.gui.view.devtools.app_devtools_interface import (
                AppDevtoolsInterface,
            )
            self.devtools_interface = AppDevtoolsInterface(self.ctx, parent=self)
            self._add_auxiliary_interface(self.devtools_interface)

            # 资源管理
            from one_dragon_qt.view.resource_manager_interface import (
                ResourceManagerInterface,
            )
            self._add_auxiliary_interface(
                ResourceManagerInterface(
                    self.ctx,
                    self.download_queue,
                    parent=self,
                ),
            )

            # 多账号管理
            from zzz_od.gui.view.accounts.app_accounts_interface import (
                AccountsInterface,
            )
            self.accounts_interface = AccountsInterface(
                self.ctx, parent=self, miyoushe=self.chat_controller.miyoushe, chat=self.chat_controller
            )
            self.accounts_interface.local_accounts.account_edited.connect(self.navigationInterface.refresh_account)
            self.add_sub_interface(self.accounts_interface)

            # 设置
            from zzz_od.gui.view.setting.app_setting_interface import (
                AppSettingInterface,
            )
            settings = AppSettingInterface(self.ctx, parent=self)
            self.add_sub_interface(settings, position=NavigationItemPosition.BOTTOM)
            for source in (settings, self.tools_interface):
                self.navigationInterface.register_search(
                    source.objectName(), source.matches_query, source.open_query
                )

            # 连接导航变化信号
            self.stackedWidget.currentChanged.connect(self._on_navigation_changed)

        def _add_auxiliary_interface(self, interface: BaseInterface) -> None:
            """保留原页面及路由，通过工具箱访问。"""
            self._auxiliary_routes.add(interface.objectName())
            self.add_sub_interface(interface)
            self.navigationInterface.widget(interface.objectName()).hide()

        def _refresh_back_navigation(self, has_secondary: bool = False) -> None:
            current = self.stackedWidget.currentWidget()
            auxiliary = current is not None and current.objectName() in self._auxiliary_routes
            active = has_secondary or auxiliary
            self._back_nav_btn.set_active(active)
            row = self.navigationInterface.widget('back_nav_btn')
            if row is not None:
                row.setVisible(active)

        def _update_back_btn_for_interface(self, interface: BaseInterface) -> None:
            super()._update_back_btn_for_interface(interface)
            self._refresh_back_navigation(self._back_nav_btn.active)

        def _on_secondary_state_changed(self, has_secondary: bool) -> None:
            self._refresh_back_navigation(has_secondary)

        def _on_back_nav_clicked(self) -> None:
            current = self.stackedWidget.currentWidget()
            wrapper = current.stacked_widget.currentWidget() if isinstance(current, PivotNavigatorInterface) else None
            if isinstance(wrapper, PageStackWrapper) and wrapper.is_secondary_shown:
                super()._on_back_nav_clicked()
            elif current is not None and current.objectName() in self._auxiliary_routes:
                self.switchTo(self.tools_interface)

        def _on_navigation_changed(self, index):
            """导航变化时的处理"""
            self._last_stack_idx = index

        def _apply_developer_mode_visibility(self) -> None:
            """刷新绝区零开发工具导航和通用高级控件。"""
            super()._apply_developer_mode_visibility()
            if hasattr(self, 'devtools_interface'):
                nav_widget = self.navigationInterface.widget(
                    self.devtools_interface.objectName()
                )
                if nav_widget is not None:
                    nav_widget.hide()

        def _on_instance_active_event(self, event) -> None:
            """
            切换实例后 更新title 这是context的事件 不能更新UI
            :return:
            """
            self._context_event_signal.instance_changed.emit()

        def _on_instance_active_signal(self) -> None:
            """
            切换实例后 更新title 这是Signal 可以更新UI
            :return:
            """
            self.setWindowTitle(APP_TITLE)
            self.navigationInterface.refresh_account()
            self.overview_interface.refresh_status()
            self.tasks_interface.tasks_page.refresh_status()
            self.chat_controller.account_changed()
            if self.accounts_interface.local_accounts.isVisible():
                self.accounts_interface.local_accounts.on_interface_shown()

        def on_ctx_ready(self) -> None:
            """工厂注册完成后清理早期缓存，界面刷新通过 Qt 信号回到主线程。"""
            if self.ctx.ready_for_application:
                self.ctx.app_group_manager.clear_config_cache()
                super().on_ctx_ready()
            self.context_ready.emit()

        def _on_context_ready_signal(self) -> None:
            self.overview_interface.refresh_status()
            self.tasks_interface.tasks_page.refresh_status()
            self.schedule_interface.refresh()
            if not self.ctx.ready_for_application:
                self.overview_interface.status_label.setText('初始化失败，请查看日志后重启')
                self.overview_interface.show_info_bar('初始化未完成', '请检查日志和运行环境后重新启动。', duration=8000)

        def _update_version(self, versions: tuple[str, str, str]) -> None:
            """
            更新版本显示
            @param versions: (启动器版本, 代码版本, 启动器类型tag)
            @return:
            """
            if not self.ctx.project_config.launcher_update_enabled:
                self.titleBar.setVersion(APP_VERSION)
                self.titleBar.launcherVersionButton.setVisible(False)
                self.titleBar.setCodeVersion(versions[1])
                self.titleBar.codeVersionButton.setVisible(bool(versions[1]))
                self.titleBar.codeVersionButton.setText('构建')
                self.titleBar.codeVersionButton.setToolTip(f'构建版本 {versions[1]}，点击复制；连点七次开启开发者模式')
                self.titleBar.setLaunchTag(versions[2])
                return
            self.titleBar.setLauncherVersion(versions[0])
            self.titleBar.setCodeVersion(versions[1])
            self.titleBar.setLaunchTag(versions[2])
            # 产品版本固定显示在标题；诊断信息放入提示，避免窄窗挤掉标题栏文字。
            self.titleBar.launcherVersionButton.setText('启动器')
            self.titleBar.launcherVersionButton.setToolTip(f'启动器版本 {versions[0]}，点击复制')
            self.titleBar.codeVersionButton.setText('源码')
            self.titleBar.codeVersionButton.setToolTip(f'代码版本 {versions[1]}，点击复制；连点七次开启开发者模式')

        def _check_first_run(self):
            """首次运行时显示防倒卖弹窗"""
            if self.ctx.env_config.is_first_run:
                from one_dragon_qt.widgets.welcome_dialog import WelcomeDialog
                dialog = WelcomeDialog(self, gt('欢迎使用蕾米埃尔小助手'))
                if dialog.exec():
                    self.ctx.env_config.is_first_run = False

        def _after_app_launch(self):
            """异步处理应用启动后需要处理的事情"""
            self._check_version_runner.start()
            self._check_first_run()
            self.update_controller.check_startup()
            self.check_resource_updates(force=True)
            self.on_welcome_dialog_closed()

        def _show_assistant(self) -> None:
            """从桌宠返回主窗口，恢复最小化状态并激活。"""
            self.tray.restore()

        def _open_chat(self) -> None:
            """桌宠与主窗口使用同一份对话和配置。"""
            self._show_assistant()
            self.switchTo(self.chat_interface)

        def _open_chat_task_settings(self, issue: ApplicationIssue) -> bool:
            """从桌宠或主窗口定位真实配置，并提供返回原对话的入口。"""
            from zzz_od.gui.services.preparation_navigation import (
                open_preparation_issue,
            )

            if issue.main_route == 'tasks_interface':
                manager = self.app_setting_manager
                if not manager.discovery_complete:
                    raise ValueError('任务设置还在加载，请稍后再试')
                if issue.app_id not in manager.settable_app_ids:
                    raise ValueError('这项任务没有单独的设置，请核对运行报告里的原因')
            self._open_chat()
            return open_preparation_issue(self.chat_interface, self.ctx, issue)

        def _open_pet_chat(self) -> None:
            """主窗口可以留在托盘，小窗使用同一个对话控制器。"""
            if self.pet_chat_window is None:
                self.pet_chat_window = PetChatWindow(self.chat_controller)
                self.pet_chat_window.assistant_requested.connect(self._open_chat)
            pet = self.desktop_pet_manager.pet
            anchor = pet.pos() + QPoint(pet.width() + 12, 0) if pet is not None else None
            self.pet_chat_window.show_near(anchor)

        def _request_exit(self) -> None:
            """恢复窗口以显示原有退出确认，再执行整个程序的关闭流程。"""
            self._show_assistant()
            self.close()

        def closeEvent(self, event: QCloseEvent) -> None:
            """窗口关闭事件"""
            super().closeEvent(event)
            if not event.isAccepted():
                return
            self._launch_timer.stop()
            self.chat_controller.shutdown()
            self.tray.shutdown()
            if self.pet_chat_window is not None:
                self.pet_chat_window.close()
                self.pet_chat_window.deleteLater()
                self.pet_chat_window = None
            self.update_controller.shutdown()
            self.desktop_pet_manager.shutdown()
            self.schedule_controller.shutdown()
            self.overview_interface.on_interface_hidden()
            self.tasks_interface.on_interface_hidden()
            self.schedule_interface.on_interface_hidden()
            if hasattr(self, 'pip_btn') and self.pip_btn:
                self.pip_btn.dispose()

            if hasattr(self, "overlay_manager") and self.overlay_manager is not None:
                self.overlay_manager.shutdown()

except Exception:
    import ctypes
    import traceback
    import webbrowser

    stack_trace = traceback.format_exc()
    _init_error = f"启动蕾米埃尔小助手失败，报错信息如下:\n{stack_trace}"


# 初始化应用程序，并启动主窗口
def main() -> None:
    if _init_error is not None:
        # 显示错误弹窗，询问用户是否打开排障文档
        error_message = f"启动蕾米埃尔小助手失败,报错信息如下:\n{stack_trace}\n\n是否打开排障文档查看解决方案?"
        # MB_ICONERROR | MB_OKCANCEL = 0x10 | 0x01 = 0x11
        # 返回值: IDOK = 1, IDCANCEL = 2
        result = ctypes.windll.user32.MessageBoxW(0, error_message, "错误", 0x11)

        # 如果用户点击确定，则打开排障文档
        if result == 1:  # IDOK
            webbrowser.open("https://github.com/ManSui5201314Love/RemielleAssistant/blob/main/docs/USER_GUIDE.md#配置和排查")

        sys.exit(1)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)

    _ctx = ZContext()

    # 设置主题
    setTheme(Theme[_ctx.custom_config.theme.upper()])

    # 创建并显示主窗口
    w = AppWindow(_ctx)

    w.show()
    w.activateWindow()

    # 加载配置
    init_runner = CtxInitRunner(_ctx, w)
    init_runner.start()

    # 启动应用程序事件循环
    quit_code = app.exec()

    _ctx.after_app_shutdown()

    sys.exit(quit_code)


if __name__ == "__main__":
    main()
