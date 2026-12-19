"""冻结发行包的离线界面检查，不注册输入监听或连接游戏。"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPropertyAnimation
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme
from shiboken6 import isValid

if TYPE_CHECKING:
    from zzz_od.gui.app import AppWindow


def check_release_ui(output: Path) -> dict:
    from one_dragon.envs.git_service import GitService
    from one_dragon.envs.update_service import UpdateService
    from one_dragon_qt.overlay.overlay_manager import OverlayManager
    from one_dragon_qt.widgets.install_card.code_install_card import CodeInstallCard
    from remielle_core.vision import self_check
    from zzz_od.ai.provider import DeepSeekProvider
    from zzz_od.ai.storage import ConversationStore, SecretStore
    from zzz_od.branding import APP_VERSION
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.app import AppWindow
    from zzz_od.gui.desktop_pet import DesktopPetManager
    from zzz_od.gui.services.chat_controller import ChatController
    from zzz_od.update_service import REPOSITORY, ReleaseAsset, ReleaseInfo
    from zzz_od.update_service import UpdateService as ProductUpdateService

    output.mkdir(parents=True, exist_ok=True)
    # 冻结包必须实际执行加解密，单纯打开页面无法发现 win32crypt 漏包。
    crypto_root = output / 'isolated-crypto'
    secrets = SecretStore(crypto_root / 'test-key.bin')
    test_key = 'offline-smoke-dummy-key'
    secrets.save(test_key)
    assert secrets.read() == test_key and test_key.encode() not in secrets.path.read_bytes()
    secrets.delete()
    assert secrets.read() == ''
    conversations = ConversationStore(crypto_root / 'conversations')
    conversation_id = conversations.create(1)['id']
    user_index, _ = conversations.begin(1, conversation_id, '离线测试')
    exchange = [{'role': 'user', 'content': '离线测试'},
                {'role': 'assistant', 'content': '离线回答', 'reasoning_content': 'offline-smoke-private-state'}]
    conversations.complete(1, conversation_id, user_index, '离线回答', exchange)
    assert ConversationStore(conversations.root).context(1, conversation_id) == exchange
    protocol_file = next((conversations.root / '01').glob('*.json'))
    assert b'offline-smoke-private-state' not in protocol_file.read_bytes()
    conversations.delete(1, conversation_id)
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
          patch('zzz_od.gui.app.DesktopPetManager',
                side_effect=lambda parent: DesktopPetManager(parent, config_path=output / 'isolated-pet.json')),
          patch('zzz_od.gui.services.chat_controller.ChatController',
                side_effect=lambda ctx, schedules, parent: ChatController(
                    ctx, schedules, parent, root=output / 'isolated-chat')),
          patch.object(DeepSeekProvider, 'complete') as model_query,
          patch.object(ProductUpdateService, 'fetch_latest') as product_query,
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
                window.switchTo(window.chat_interface)
                window.chat_interface.on_interface_shown()
                window.chat_interface.settings_panel.show()
                app.processEvents()
                filename = f'packaged-chat-settings-{theme.value.lower()}.png'
                window.chat_interface.settings_panel.grab().save(str(output / filename))
                screenshots.append(filename)
                window.chat_interface.settings_panel.reject()
                window.chat_interface._show_api()
                app.processEvents()
                filename = f'packaged-chat-api-{theme.value.lower()}.png'
                window.chat_interface.api_panel.grab().save(str(output / filename))
                screenshots.append(filename)
                window.chat_interface.api_panel.reject()
                window.chat_controller.messages = [{'role': 'assistant', 'content': '离线讲解示意。',
                    'state': 'complete', 'diagrams': [{'id': 'smoke-flow', 'kind': 'flow', 'title': '操作与结果',
                    'basis': '离线示例，没有运行游戏。', 'items': [
                        {'label': '提交', 'detail': '已受理不等于已完成。'},
                        {'label': '核对', 'detail': '查询任务真实结果。'}]}]}]
                window.chat_controller.changed.emit()
                diagram = window.chat_interface.transcript.items[-1].diagrams.cards[0]
                diagram.buttons[1].click()
                assert diagram.detail.text() == '查询任务真实结果。'
                app.processEvents()
                filename = f'packaged-chat-diagram-{theme.value.lower()}.png'
                window.grab().save(str(output / filename))
                screenshots.append(filename)
                # 确认卡使用静态离线样例；不创建模型轮次或执行真实工具。
                _check_new_ai_features(window, output, screenshots, theme.value.lower())
                window.chat_interface.approval_title.setText('创建定时计划 · 离线界面样例')
                window.chat_interface.approval_details.setPlainText(
                    '账号：当前账号\n任务：每日流程\n时间：每天 09:00（电脑本地时间）\n'
                    '忙碌时排队；电脑和应用需要保持运行。')
                window.chat_interface.approval_card.show()
                app.processEvents()
                filename = f'packaged-chat-approval-{theme.value.lower()}.png'
                window.grab().save(str(output / filename))
                screenshots.append(filename)
                window.chat_interface.approval_card.hide()
                # 从实际桌宠信号打开独立小窗，主窗口保持隐藏。
                window.hide()
                window.desktop_pet_manager.talk_requested.emit()
                pet_chat = window.pet_chat_window
                assert pet_chat is not None and pet_chat.page.controller is window.chat_controller
                assert pet_chat.isVisible() and not window.isVisible()
                app.processEvents()
                filename = f'packaged-pet-chat-{theme.value.lower()}.png'
                pet_chat.grab().save(str(output / filename))
                screenshots.append(filename)
                pet_chat.close()
                assert not window.chat_controller._closed.is_set()
                window.tray.restore_action.trigger()
                assert window.isVisible()
                assert '蕾米埃尔小助手' in window.tray.icon.toolTip()
                window.tray.menu.popup(QPoint(40, 40))
                app.processEvents()
                filename = f'packaged-tray-menu-{theme.value.lower()}.png'
                window.tray.menu.grab().save(str(output / filename))
                screenshots.append(filename)
                window.tray.menu.close()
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
                window.switchTo(window.tools_interface)
                app.processEvents()
                filename = f'packaged-tools-{theme.value.lower()}.png'
                window.grab().save(str(output / filename))
                screenshots.append(filename)
                with patch.object(ctx.env_config, 'update'):
                    window.update_controller.show_current_notes()
                notes_dialog = window.update_controller.dialog
                assert APP_VERSION in notes_dialog.version_label.text()
                assert notes_dialog.notes.isReadOnly() and '蕾米埃尔' in notes_dialog.notes.toPlainText()
                app.processEvents()
                filename = f'packaged-update-letter-{theme.value.lower()}.png'
                notes_dialog.grab().save(str(output / filename))
                screenshots.append(filename)
                example_asset = ReleaseAsset('RemielleAssistant-Setup-0.99.0.exe',
                    f'{REPOSITORY}/releases/download/v0.99.0/RemielleAssistant-Setup-0.99.0.exe',
                    100 * 1024 * 1024, '0' * 64)
                example_release = ReleaseInfo('0.99.0', '离线验收示例',
                    '这是离线界面验收示例，不代表已经发布新版本。\n亲爱的，这次的更新信也可以在助手里读到。',
                    f'{REPOSITORY}/releases/tag/v0.99.0', '', example_asset)
                window.update_controller._show_dialog(example_release)
                update_dialog = window.update_controller.dialog
                assert '0.99.0' in update_dialog.version_label.text()
                app.processEvents()
                filename = f'packaged-update-prompt-{theme.value.lower()}.png'
                update_dialog.grab().save(str(output / filename))
                screenshots.append(filename)
                update_dialog.close()
                window.desktop_pet_manager.show_pet(QPoint(80, 80), 0)
                pet = window.desktop_pet_manager.pet
                assert pet.isVisible() and pet.mascot.pose_count == 6
                app.processEvents()
                filename = f'packaged-pet-{theme.value.lower()}.png'
                pet.grab().save(str(output / filename))
                screenshots.append(filename)
                pet.close()
            launcher_query.assert_not_called()
            product_query.assert_not_called()
            model_query.assert_not_called()
            result = {'success': True, 'version': APP_VERSION, 'remielle_core': self_check(),
                      'factory_count': len(ctx.factory_manager.plugin_infos),
                      'default_task_count': len(ctx.run_context.default_group_apps),
                      'factory_scan_failures': len(ctx.factory_manager.scan_failures),
                      'route_count': window.stackedWidget.count(), 'controller_initialized': ctx.controller is not None,
                      'keyboard_listener_started': ctx._btn_listener_started, 'screenshots': screenshots,
                      'legacy_launcher_button_hidden': window.titleBar.launcherVersionButton.isHidden(),
                      'legacy_launcher_card_absent': resource_page.launcher_opt is None,
                      'model_resource_card_count': len(resource_page.model_resource_cards),
                      'launcher_update_enabled': ctx.project_config.launcher_update_enabled}
            result.update(update_views_checked=True, desktop_pet_checked=True,
                          pet_configuration_isolated=True, startup_network_skipped=True,
                          ai_views_checked=True, ai_configuration_isolated=True, ai_network_skipped=True,
                          ai_dpapi_roundtrip_checked=True, pet_chat_checked=True, application_tray_checked=True)
            result.update(generative_ui_checked=True, generative_ui_component_count=9,
                          memory_management_checked=True, memory_dpapi_roundtrip_checked=True,
                          main_pet_component_sync_checked=True, component_history_restore_checked=True)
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


def _check_new_ai_features(window: AppWindow, output: Path, screenshots: list[str], theme: str) -> None:
    """通过发行包的真实控件与存储检查新功能，使用独立账号数据。"""
    from PySide6.QtGui import QColor, QPalette

    from zzz_od.ai.generative_ui.tools import UIStateManager
    from zzz_od.ai.memory import MemoryStore
    from zzz_od.gui.generative_ui.renderer import create_component
    from zzz_od.gui.widgets.remielle_theme import skin_palette

    app = QApplication.instance()
    controller = window.chat_controller
    account = controller.account_id
    store = controller.memory_store
    entry = store.remember(account, kind='preference', topic='离线验收', text='偏好简洁回答',
                           source={'origin': 'manual', 'conversation_id': None,
                                   'message_index': None, 'quote': ''},
                           expected_revision=store.snapshot(account)['revision'])
    assert MemoryStore(store.root).snapshot(account)['entries'][0]['text'] == '偏好简洁回答'
    assert '偏好简洁回答'.encode() not in (store.root / f'{account:02d}.bin').read_bytes()
    page = window.chat_interface
    page._show_memory()
    panel = page.memory_panel
    assert panel.entries.count() == 1
    panel.body.setPlainText('偏好直接而简洁的回答')
    panel.save_button.click()
    assert controller.memory_snapshot()['entries'][0]['text'] == '偏好直接而简洁的回答'
    app.processEvents()
    filename = f'packaged-memory-{theme}.png'
    assert panel.grab().save(str(output / filename))
    screenshots.append(filename)
    panel.reject()
    assert controller.delete_memory(account, store.snapshot(account)['revision'], entry['id'])
    assert not MemoryStore(store.root).snapshot(account)['entries']

    props = {
        'tabs': {'items': [{'id': 'a', 'label': '击破', 'content': '创造输出窗口'},
                           {'id': 'b', 'label': '支援', 'content': '提供增益'}]},
        'calculator': {'template': 'pull_budget', 'values': {'currency': 1600, 'cost_per_pull': 160, 'tickets': 2}},
        'chart': {'kind': 'bar', 'labels': ['示例'], 'series': [{'name': '资源', 'values': [10]}], 'unit': '个', 'scope': '离线示例'},
        'form': {'mode': 'local', 'fields': [{'id': 'goal', 'type': 'text', 'label': '目标', 'required': False}]},
        'checklist': {'origin': 'planning', 'items': [{'id': 'check', 'label': '核对配置', 'done': False}]},
        'flowchart': {'direction': 'horizontal', 'nodes': [
            {'id': 'check', 'label': '核对', 'content': '核对配置'},
            {'id': 'ready', 'label': '就绪', 'content': '等待确认'}],
            'edges': [{'from': 'check', 'to': 'ready'}]},
        'timeline': {'events': [{'id': 'later', 'time': '04:00', 'title': '计划', 'content': '离线安排示例', 'status': 'planned'}]},
        'comparison': {'objects': [{'id': 'a', 'label': '方案一'}, {'id': 'b', 'label': '方案二'}],
                       'rows': [{'label': '耗时', 'values': [None, None]}]},
        'dashboard': {'metrics': [{'id': 'energy', 'label': '电量', 'value': None, 'unit': '点'}]},
    }
    components = []
    for kind, values in props.items():
        data = {'component_id': kind, 'type': kind, 'title': '离线验收', 'props': values,
                'source': {'kind': 'example', 'label': '离线测试', 'scope': '仅验收布局'}}
        widget = create_component(data, {})
        widget.setAutoFillBackground(True)
        colors = widget.palette()
        colors.setColor(QPalette.ColorRole.Window, QColor(skin_palette().canvas))
        widget.setPalette(colors)
        widget.resize(620, 650)
        widget.show()
        app.processEvents()
        filename = f'packaged-component-{kind}-{theme}.png'
        assert widget.grab().save(str(output / filename))
        screenshots.append(filename)
        widget.close()
        widget.deleteLater()
        components.append(data)
    manager = UIStateManager('a' * 32)
    for offset in range(0, len(components), 3):
        manager.add({'schema_version': 1, 'layout': 'vertical', 'components': components[offset:offset + 3]})
    controller.new_conversation()
    controller.store.append(account, controller.current_conversation_id, 'assistant', '离线交互验收', ui=manager.document())
    controller.reload()
    window.desktop_pet_manager.talk_requested.emit()
    pet = window.pet_chat_window
    card = page.transcript.items[-1].ui_content.cards['tabs']
    card.buttons[1].click()
    app.processEvents()
    assert pet.page.transcript.items[-1].ui_content.cards['tabs'].state['selected'] == 'b'
    calculator = page.transcript.items[-1].ui_content.cards['calculator']
    calculator.inputs['currency'].setValue(3200)
    assert '22' in calculator.result.text()
    controller.reload()
    assert page.transcript.items[-1].ui_content.cards['tabs'].state['selected'] == 'b'
    assert page.transcript.items[-1].ui_content.cards['calculator'].state['values']['currency'] == 3200
    pet.hide()
    window.show()
