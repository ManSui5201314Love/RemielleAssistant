"""冻结发行包的离线界面检查，不注册输入监听或连接游戏。"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPropertyAnimation
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme
from shiboken6 import isValid


def check_release_ui(output: Path) -> dict:
    from one_dragon.envs.git_service import GitService
    from one_dragon.envs.update_service import UpdateService
    from one_dragon_qt.overlay.overlay_manager import OverlayManager
    from one_dragon_qt.widgets.install_card.code_install_card import CodeInstallCard
    from zzz_od.branding import APP_VERSION
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.app import AppWindow

    output.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    from qfluentwidgets import setFontFamilies
    font_path = Path("C:/Windows/Fonts/msyh.ttc")
    if font_path.is_file():
        QFontDatabase.addApplicationFont(str(font_path))
    setFontFamilies(["Microsoft YaHei", "Microsoft YaHei UI", "Segoe UI"])
    app.setFont(QFont("Microsoft YaHei", 10))
    with (patch.object(AppWindow, '_after_app_launch'),
          patch.object(GitService, 'fetch_page_commit', return_value=[]),
          patch.object(GitService, 'fetch_total_commit', return_value=0),
          patch.object(OverlayManager, 'create', return_value=None),
          patch.object(CodeInstallCard, 'check_and_update_display'),
          patch.object(UpdateService, 'get_launcher_version_info') as launcher_query):
        ctx = ZContext()
        from one_dragon.base.operation.application.execution_history import (
            ExecutionHistory,
        )
        from zzz_od.gui.dialog.execution_report_dialog import ExecutionReportDialog
        ctx.__dict__["execution_history"] = ExecutionHistory(output / "isolated-reports" / "runs.json")
        history = ctx.execution_history
        report_id = history.begin('离线验收示例', 1, 'default')
        history.task(report_id, '体力刷本', 1, 'default', 'blocked', '缺体力计划：请添加副本与次数')
        history.task(report_id, '领取邮件', 1, 'default', 'succeeded', '邮件奖励领取完成')
        history.task(report_id, '恢复游戏', 1, 'default', 'failed', '恢复超时：未能识别游戏画面')
        history.finish(report_id, 'failed', '存在未执行和失败任务，请检查配置与游戏状态')
        window = AppWindow(ctx)
        window._launch_timer.stop()
        window.schedule_controller._timer.stop()
        ctx.register_application_factory()
        ctx.compendium_service.reload()
        ctx.app_group_manager.set_default_apps(ctx.run_context.default_group_apps)
        ctx.ready_for_application = True
        window.on_ctx_ready()
        window.show()
        window._check_version_runner.run()
        app.processEvents()
        assert window.titleBar.launcherVersionButton.isHidden()
        assert ctx.project_config.launcher_update_enabled is False
        screenshots = []
        routes = {window.stackedWidget.widget(i).objectName() for i in range(window.stackedWidget.count())}
        assert "plugin_interface" not in routes and "home_interface" not in routes
        window.app_setting_manager.discover()
        try:
            for theme in (Theme.LIGHT, Theme.DARK):
                setTheme(theme)
                window.switchTo(window.tasks_interface)
                window.tasks_interface.on_interface_shown()
                for task_id in sorted(window.app_setting_manager.settable_app_ids):
                    if window.tasks_interface.tasks_page.select_task(task_id):
                        break
                app.processEvents()
                filename = f'packaged-tasks-{theme.value.lower()}.png'
                window.grab().save(str(output / filename))
                screenshots.append(filename)
                report = ExecutionReportDialog(ctx.execution_history, window)
                report_text = report.content.toPlainText()
                assert report.content.isReadOnly()
                assert all(text in report_text for text in ('缺体力计划', '恢复超时', '完成', '失败', '开始：', '结束：'))
                report.show()
                for animation in report.findChildren(QPropertyAnimation):
                    animation.setCurrentTime(animation.duration())
                app.processEvents()
                filename = f'packaged-report-{theme.value.lower()}.png'
                report.grab().save(str(output / filename))
                screenshots.append(filename)
                report.close()
                for animation in report.findChildren(QPropertyAnimation):
                    animation.setCurrentTime(animation.duration())
                app.processEvents()
                assert not report.isVisible()
                report.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                assert not isValid(report)
                window.switchTo(window.overview_interface)
                app.processEvents()
                filename = f'packaged-overview-{theme.value.lower()}.png'
                window.grab().save(str(output / filename))
                screenshots.append(filename)
                settings_page = next(window.stackedWidget.widget(i) for i in range(window.stackedWidget.count())
                                     if window.stackedWidget.widget(i).objectName() == 'app_setting_interface')
                window.switchTo(settings_page)
                settings_page.on_interface_shown()
                for index, name in enumerate(('game', 'environment', 'notifications', 'appearance')):
                    settings_page.categories.setCurrentRow(index)
                    app.processEvents()
                    filename = f'packaged-settings-{name}-{theme.value.lower()}.png'
                    window.grab().save(str(output / filename))
                    screenshots.append(filename)
                    settings_page.search.setText('不存在的设置关键词')
                    app.processEvents()
                    assert not settings_page.empty_label.isHidden()
                    settings_page.search.clear()
                    app.processEvents()
                resources = next(window.stackedWidget.widget(i) for i in range(window.stackedWidget.count())
                                 if window.stackedWidget.widget(i).objectName() == 'resource_manager_interface')
                window.switchTo(resources)
                resources.on_interface_shown()
                app.processEvents()
                resource_page = resources.stacked_widget.currentWidget()
                assert resource_page.launcher_opt is None
                assert len(resource_page.model_resource_cards) == len(ctx.model_config.get_model_resources())
                assert resource_page.ocr_opt is not None
                filename = f'packaged-resources-{theme.value.lower()}.png'
                window.grab().save(str(output / filename))
                screenshots.append(filename)
            launcher_query.assert_not_called()
            result = {'success': True, 'version': APP_VERSION,
                      'factory_count': len(ctx.factory_manager.plugin_infos),
                      'default_task_count': len(ctx.run_context.default_group_apps),
                      'factory_scan_failures': len(ctx.factory_manager.scan_failures),
                      'route_count': window.stackedWidget.count(), 'controller_initialized': ctx.controller is not None,
                      'keyboard_listener_started': ctx._btn_listener_started, 'screenshots': screenshots,
                      'legacy_launcher_button_hidden': window.titleBar.launcherVersionButton.isHidden(),
                      'legacy_launcher_card_absent': resource_page.launcher_opt is None,
                      'model_resource_card_count': len(resource_page.model_resource_cards),
                      'launcher_update_enabled': ctx.project_config.launcher_update_enabled}
            assert result['factory_count'] >= 20
            assert result['default_task_count'] == 20 and result['factory_scan_failures'] == 0
            assert not result['controller_initialized'] and not result['keyboard_listener_started']
        finally:
            window.close()
            app.processEvents()
            ctx.after_app_shutdown()
            # close 只隐藏窗口；在 QApplication 退出前完成 Qt 对象的延迟销毁。
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
        result['window_destroyed'] = not isValid(window)
        assert result['window_destroyed']
    return result
