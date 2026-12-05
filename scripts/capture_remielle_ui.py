"""在临时配置中渲染真实 Qt 页面；截图使用演示数据，不访问游戏或外部服务。"""
# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QFont, QFontDatabase, QMovie
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import Theme, setFontFamilies, setTheme

from one_dragon.utils import os_utils


@contextmanager
def isolated_runtime() -> Iterator[Path]:
    """先释放 GIF 与日志句柄，再由标准临时目录管理器清理演示数据。"""
    with tempfile.TemporaryDirectory(prefix='remielle-ui-') as runtime_name:
        try:
            yield Path(runtime_name)
        finally:
            app = QApplication.instance()
            if app is not None:
                for widget in app.topLevelWidgets():
                    for movie in widget.findChildren(QMovie):
                        movie.stop()
                        movie.setFileName('')
            logging.shutdown()
            os_utils.set_work_dir(None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'work/ui-preview/native')
    parser.add_argument('--chat-only', action='store_true', help='只渲染对话、设置、讲解图与桌宠')
    options = parser.parse_args()
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    def report_error(kind: type, value: BaseException, traceback: object) -> None:
        errors.append(f'{kind.__name__}: {value}')
        sys.__excepthook__(kind, value, traceback)

    sys.excepthook = report_error
    with isolated_runtime() as runtime:
        # 仅复制公开版本中的配置模板；不读取私人凭据、对话或运行配置。
        tracked = subprocess.check_output(['git', 'ls-files', '-z', 'config'], cwd=ROOT).decode().split('\0')
        for name in filter(None, tracked):
            target = runtime / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        shutil.copytree(ROOT / 'assets', runtime / 'assets')
        os_utils.set_work_dir(runtime)
        from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
        from zzz_od.context.zzz_context import ZContext
        from zzz_od.gui.app import AppWindow
        from zzz_od.gui.view.schedule.schedule_interface import ScheduleEditor
        from zzz_od.gui.widgets.miyoushe_dialog import MiyousheDialog

        app = QApplication.instance() or QApplication([])
        for font in ('msyh.ttc', 'msyhbd.ttc'):
            QFontDatabase.addApplicationFont(f'C:/Windows/Fonts/{font}')
        setFontFamilies(['Microsoft YaHei', 'Microsoft YaHei UI', 'Segoe UI'])
        app.setFont(QFont('Microsoft YaHei', 10))
        schedules = ScheduleConfig(runtime / 'config/schedule.yml')
        schedules.save_tasks([
            ScheduleTask('preview-daily', '晚间日常', 1, 'one_dragon', time='20:00'),
            ScheduleTask('preview-weekly', '周末体力', 1, 'charge_plan', repeat='weekly', weekdays=[6, 7], time='10:00'),
            ScheduleTask('preview-once', '下次登录', 1, 'one_dragon', repeat='once',
                         date=(date.today() + timedelta(days=1)).isoformat(), time='19:00', enabled=False),
        ])
        with patch.object(AppWindow, '_after_app_launch'), patch('zzz_od.gui.app.OverlayManager.create', return_value=None), \
                patch('zzz_od.gui.services.schedule_controller.ScheduleConfig', return_value=schedules):
            ctx = ZContext()
            ctx.one_dragon_config.current_active_instance.name = '绳匠 · 演示账号'
            window = AppWindow(ctx)
            window._launch_timer.stop()
            window.schedule_controller._timer.stop()
            ctx.register_application_factory()
            ctx.compendium_service.reload()
            ctx.app_group_manager.set_default_apps(ctx.run_context.default_group_apps)
            group = ctx.app_group_manager.get_one_dragon_group_config(ctx.current_instance_idx)
            for app_id in ('coffee', 'scratch_card', 'video_store', 'engagement_reward', 'charge_plan'):
                group.set_app_enable(app_id, True)
            for app_id in ('coffee', 'scratch_card'):
                record = ctx.run_context.get_run_record(app_id, ctx.current_instance_idx)
                if record is not None:
                    record.update_status(record.STATUS_SUCCESS)
            ctx.ready_for_application = True
            window.on_ctx_ready()
            window.navigationInterface.refresh_account()
            window.resize(1440, 960)
            window.show()
            sizes: dict[str, list[int]] = {}

            def capture(name: str, target: QWidget | None = None) -> None:
                target = window if target is None else target
                app.processEvents()
                indicator = window.navigationInterface.panel.indicator
                if indicator.isVisible():
                    spy = QSignalSpy(indicator.aniFinished)
                    if not spy.wait(2000):
                        errors.append(f'导航动画超时：{name}')
                QTest.qWait(100)
                assert target.grab().save(str(output / f'{name}.png'))
                sizes[name] = [target.width(), target.height()]

            for theme in (Theme.LIGHT, Theme.DARK):
                window.resize(1440, 960)
                setTheme(theme)
                suffix = theme.value.lower()
                for name, page in (
                    ('overview', window.overview_interface), ('tasks', window.tasks_interface),
                    ('run', window.run_interface), ('schedule', window.schedule_interface),
                    ('tools', window.tools_interface), ('chat-welcome', window.chat_interface),
                    ('account', next(window.stackedWidget.widget(i) for i in range(window.stackedWidget.count())
                                     if window.stackedWidget.widget(i).objectName() == 'app_accounts_interface')),
                ):
                    if options.chat_only and name != 'chat-welcome':
                        continue
                    window.switchTo(page)
                    if name == 'chat-welcome':
                        window.chat_controller.messages = []
                        window.chat_controller.changed.emit()
                    capture(f'{name}-{suffix}')
                settings = next(window.stackedWidget.widget(i) for i in range(window.stackedWidget.count())
                                if window.stackedWidget.widget(i).objectName() == 'app_setting_interface')
                window.switchTo(settings)
                for index, name in enumerate(('game', 'environment', 'notification', 'appearance')):
                    settings.categories.setCurrentRow(index)
                    if not options.chat_only:
                        capture(f'settings-{name}-{suffix}')
                window.switchTo(window.chat_interface)
                window.chat_controller.messages = [
                    {'role': 'user', 'content': '看看今天的任务，再安排一个晚上运行的计划。', 'state': 'complete'},
                    {'role': 'assistant', 'content': '好好市民，咖啡店已经完成。要安排晚上的日常，先把时间确定下来吧。',
                     'state': 'complete', 'tool_steps': [{'id': 'demo', 'name': 'get_account_state', 'title': '查看账号状态',
                                                        'state': 'complete', 'detail': '演示记录：咖啡店已完成。',
                                                        'commentary': '先看看记录，免得让你白忙一场。'}]},
                ]
                window.chat_controller.changed.emit()
                capture(f'chat-conversation-{suffix}')
                page = window.chat_interface
                page._show_settings()
                capture(f'chat-preferences-{suffix}', page.settings_panel)
                page.settings_panel.reject()
                page._show_api()
                capture(f'chat-api-{suffix}', page.api_panel)
                page.api_panel.reject()
                # 讲解只展示职责与状态衔接，样例不冒充实际账号或实跑结果。
                window.chat_controller.messages = [
                    {'role': 'user', 'content': '队伍的三个位置怎么配合？每日任务又是怎么衔接的？', 'state': 'complete'},
                    {'role': 'assistant', 'content': '共犯小姐，先把三个位置拆开看。点选下面的位置，就能看到它负责的事。',
                     'state': 'complete', 'diagrams': [{
                         'id': 'preview-team', 'kind': 'team', 'title': '三个位置，各自接住一环',
                         'basis': '通用职责示意，实际搭配需核对角色机制与当前账号。',
                         'items': [{'label': '主输出', 'detail': '利用队友创造的窗口集中输出。具体站场和出手时机取决于代理人机制。'},
                                   {'label': '支援', 'detail': '为队伍提供增益或衔接能力，再将出手机会交给合适的队友。'},
                                   {'label': '击破', 'detail': '围绕敌方失衡创造窗口，衔接输出；具体队伍未必需要固定这三个位置。'}]}]},
                    {'role': 'assistant', 'content': '任务也按顺序交接。被受理，还要继续等到真实的执行结果。',
                     'state': 'complete', 'diagrams': [{
                         'id': 'preview-flow', 'kind': 'flow', 'title': '从配置到运行结果', 'basis': '程序流程讲解，未启动游戏任务。',
                         'items': [{'label': '核对配置', 'detail': '检查当前账号的任务与前置设置，缺少配置时先处理。'},
                                   {'label': '提交调度', 'detail': '复用同一调度器，忙碌时按既有策略处理。'},
                                   {'label': '执行与收尾', 'detail': '保持运行权，等待任务和清理步骤结束。'},
                                   {'label': '核对结果', 'detail': '查看真实报告中的完成、失败或停止，不将已受理当作完成。'}]}]},
                ]
                window.chat_controller.changed.emit()
                window.chat_controller.current_conversation_id = 'preview-diagrams'
                window.chat_controller.conversations = [{'id': 'preview-diagrams', 'title': '队伍与任务演示'}]
                window.chat_controller.changed.emit()
                page.transcript.items[1].diagrams.cards[0].buttons[1].click()
                capture(f'chat-diagrams-{suffix}')
                from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
                pet = PetChatWindow(window.chat_controller)
                pet.resize(640, 660)
                pet.show()
                capture(f'pet-diagrams-{suffix}', pet)
                pet.page.history_button.click()
                capture(f'pet-history-{suffix}', pet)
                assert pet.page.main.isHidden() and pet.page.history_panel.width() > 500
                pet.page.history_panel.back_button.click()
                assert pet.page.main.isVisible()
                pet.close()
                pet.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                window.chat_controller.messages = []
                window.chat_controller.current_conversation_id = ''
                window.chat_controller.conversations = []
                window.chat_controller.changed.emit()
                if options.chat_only:
                    continue
                window.switchTo(window.schedule_interface)
                editor = ScheduleEditor(ctx, window.schedule_controller, parent=window)
                editor.show()
                capture(f'schedule-editor-{suffix}')
                editor.close()
                miyoushe = window.chat_controller.miyoushe
                dialog = MiyousheDialog(miyoushe, window)
                dialog.show()
                miyoushe.snapshot = {'state': 'not_logged_in', 'roles': []}
                miyoushe.notes = {}
                miyoushe.qr_url = 'https://example.com/remielle-ui-preview'
                miyoushe.state, miyoushe.status_text = 'pending', '离线布局演示，二维码不可用于登录，请勿扫码。'
                miyoushe._job = 'ui-preview'
                miyoushe.changed.emit()
                capture(f'miyoushe-qr-{suffix}', dialog)
                role = {'uid': '100000001', 'nickname': '绳匠 · 演示角色', 'region_name': '演示区服', 'level': 60}
                miyoushe._job, miyoushe.qr_url = '', ''
                miyoushe.snapshot = {'state': 'connected', 'roles': [role], 'selected_role': role}
                miyoushe.notes = {
                    'energy': {'current': 180, 'maximum': 240},
                    'engagement': {'current': 300, 'maximum': 400},
                    'bounty_commission': {'current': 1, 'maximum': 4},
                    'weekly_task': {'current': 2, 'maximum': 3},
                    'survey_points': {'current': 3500, 'maximum': 8000},
                    'scratch_card': 'pending', 'video_store': 'open', 'observed_at': '离线演示数据',
                }
                miyoushe.state, miyoushe.status_text = 'connected', '离线布局演示，角色与数值均为虚构，不是实际账号数据。'
                miyoushe.changed.emit()
                capture(f'miyoushe-notes-{suffix}', dialog)
                dialog.close()
                miyoushe.reload()
                for width, height in ((1280, 840), (940, 760)):
                    window.resize(width, height)
                    for name, page in (('overview', window.overview_interface), ('tasks', window.tasks_interface),
                                       ('run', window.run_interface), ('settings', settings), ('chat', window.chat_interface)):
                        window.switchTo(page)
                        capture(f'{name}-{width}-{suffix}')
                    window.chat_controller.messages = []
                    window.chat_controller.changed.emit()
                    capture(f'chat-welcome-{width}-{suffix}')
            report = {'screenshots': len(sizes), 'sizes': sizes, 'errors': errors,
                      'isolated_config': True, 'original_gifs': window.overview_interface.mascot.pose_count,
                      'controller_initialized': ctx.controller is not None, 'network_requests': 'not invoked by capture actions',
                      'compact_history_checked': True, 'deleted_pet_callbacks_checked': True}
            (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            window.ctx.signal.start_onedragon = False
            window._force_exit = True
            window.close()
            app.processEvents()
    print(json.dumps({'screenshots': len(sizes), 'errors': errors}, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
