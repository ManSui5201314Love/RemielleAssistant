"""在临时配置中渲染真实 Qt 页面；截图使用演示数据，不访问游戏或外部服务。"""
# ruff: noqa: E402

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import PropertyMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from PySide6.QtGui import QFont, QFontDatabase, QMovie
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import Theme, setFontFamilies, setTheme

from one_dragon.utils import os_utils

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_run_state import (
        ApplicationRunResult,
    )
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.services.chat_controller import ChatController
    from zzz_od.gui.view.one_dragon.remielle_run_interface import RemielleRunInterface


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


def seed_report(ctx: ZContext, runtime: Path) -> ApplicationRunResult:
    """运行页和聊天引用同一份隔离报告，切换主题不重复生成新记录。"""
    from one_dragon.base.operation.application.application_run_state import (
        ApplicationRunResult,
        RunFinishReason,
        TaskOutcome,
    )
    from one_dragon.base.operation.operation_base import OperationResult

    history = ctx.execution_history
    if not history.path.resolve().is_relative_to(runtime.resolve()):
        raise RuntimeError('拒绝向非临时目录写入演示记录')
    account = ctx.current_instance_idx
    group = 'one_dragon'
    tasks = (
        TaskOutcome('coffee', account, group, 'succeeded', '已购买咖啡'),
        TaskOutcome('random_play', account, group, 'succeeded', '已开始营业'),
        TaskOutcome('charge_plan', account, group, 'skipped', '请先选择副本和挑战次数'),
        TaskOutcome('engagement_reward', account, group, 'succeeded', '已领取奖励'),
    )
    report_id = history.begin(group, account, group)
    for task in tasks:
        history.task(report_id, task.app_id, account, group, task.state, task.status)
    history.finish(report_id, 'completed', '部分任务已跳过')
    return ApplicationRunResult(RunFinishReason.COMPLETED, group, account, group, report_id=report_id,
                                  operation_result=OperationResult(True), task_results=tasks)


def seed_receipt(chat: ChatController, runtime: Path, result: ApplicationRunResult) -> None:
    """会话使用真实任务名称、原始顺序和可校验的报告编号。"""
    from zzz_od.ai.task_receipt import make_receipt, receipt_text

    if not chat.root.resolve().is_relative_to(runtime.resolve()):
        raise RuntimeError('拒绝把演示会话写入非临时配置')
    account = chat.account_id
    for title in ('下周的体力怎么分配？', '给安比配一支队伍', '蕾米埃尔，帮我跑一下日常。'):
        identity = chat.store.create(account)['id']
        chat.store.append(account, identity, 'user', title)
    receipt = make_receipt('a' * 32, '每日任务', False, {
        'state': result.outcome, 'report_id': result.report_id,
        'tasks': [{'name': chat.ctx.run_context.get_application_name(task.app_id),
                   'state': task.state, 'status': task.status} for task in result.task_results],
    })
    chat.store.append(account, identity, 'system', receipt_text(receipt), task_receipt=receipt)
    chat.store.append(account, identity, 'assistant', '共犯小姐，体力还留着呢。选好副本和次数后，点「重试这一项」就行。')
    chat.current_conversation_id = identity
    chat.reload()


@contextmanager
def demo_run(page: RemielleRunInterface, result: ApplicationRunResult) -> Iterator[None]:
    """只在隔离演示中临时展示运行日志。"""
    ctx = page.ctx
    messages = ['[INFO] 离线演示 · 每日任务']
    for task in result.task_results:
        level = 'INFO' if task.state == 'succeeded' else 'WARNING'
        messages.append(f'[{level}] {ctx.run_context.get_application_name(task.app_id)} · {task.status}')
    with patch.object(ctx.run_context, 'last_run_result', result):
        page.on_context_state_changed()
        page._clear_log()
        page.log_card.receiver.new_logs.extend(messages)
        page.log_card.update_logs()
        try:
            yield
        finally:
            page._clear_log()
    page.on_context_state_changed()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.github/image')
    parser.add_argument('--public-images', type=Path, help='可选的离线公开图片目录，文件名为物品或代理人编号.png')
    parser.add_argument('--check-layouts', action='store_true', help='额外输出窄屏和未连接状态，须指定输出目录')
    options = parser.parse_args()
    output = options.output.resolve()
    if options.check_layouts and output == (ROOT / '.github/image').resolve():
        parser.error('检查额外尺寸时请用 --output 指定独立目录')
    output.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    def report_error(kind: type, value: BaseException, traceback: object) -> None:
        errors.append(f'{kind.__name__}: {value}')
        sys.__excepthook__(kind, value, traceback)

    sys.excepthook = report_error
    with isolated_runtime() as runtime:
        # 仅复制公开版本中的配置模板；不读取私人凭据、对话或运行配置。
        templates = subprocess.check_output(['git', 'archive', 'HEAD', 'config'], cwd=ROOT)
        with tarfile.open(fileobj=io.BytesIO(templates)) as archive:
            for member in archive:
                target = (runtime / member.name).resolve()
                if not member.isfile() or not target.is_relative_to(runtime / 'config'):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source:
                    target.write_bytes(source.read())
        tracked_assets = subprocess.check_output(['git', 'ls-files', '-z', 'assets'], cwd=ROOT).decode().split('\0')
        for name in filter(None, tracked_assets):
            target = runtime / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        os_utils.set_work_dir(runtime)
        from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
        from zzz_od.application.charge_plan.charge_plan_config import ChargePlanItem
        from zzz_od.context.zzz_context import ZContext
        from zzz_od.gui.app import AppWindow
        from zzz_od.gui.dialog.pet_chat_window import PetChatWindow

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
        from contextlib import ExitStack
        with ExitStack() as guards:
            guards.enter_context(patch('zzz_od.gui.widgets.miyoushe_images.MiyousheImages._start_next'))
            guards.enter_context(patch('socket.socket.connect', side_effect=RuntimeError('截图禁止网络请求')))
            guards.enter_context(patch('one_dragon.base.controller.pc_button.pc_button_listener.PcButtonListener.start'))
            guards.enter_context(patch('zzz_od.gui.services.chat_controller.ChatController._run', side_effect=RuntimeError('截图禁止模型调用')))
            guards.enter_context(patch('zzz_od.gui.services.update_controller.UpdateController.check_startup'))
            guards.enter_context(patch('zzz_od.gui.app.DesktopPetManager.restore'))
            guards.enter_context(patch('zzz_od.gui.services.miyoushe_controller.MiyousheController._start', return_value=False))
            guards.enter_context(patch('zzz_od.gui.services.miyoushe_controller.MiyousheController.ensure_dashboard', return_value=False))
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
                for app_id in ('coffee', 'random_play', 'engagement_reward', 'charge_plan'):
                    group.set_app_enable(app_id, True)
                plans = ctx.run_context.get_config('charge_plan', ctx.current_instance_idx, 'one_dragon')
                plans.add_plan(ChargePlanItem(plan_times=3, run_times=1))
                for app_id in ('coffee', 'random_play'):
                    record = ctx.run_context.get_run_record(app_id, ctx.current_instance_idx)
                    if record is not None:
                        record.update_status(record.STATUS_SUCCESS)
                ctx.ready_for_application = True
                window.on_ctx_ready()
                window.navigationInterface.refresh_account()
                # 演示档案只写进内存，不绑定任何真实账号或凭据。
                from PySide6.QtCore import QUrl
                from PySide6.QtNetwork import QNetworkDiskCache

                from zzz_od.gui.widgets.miyoushe_images import (
                    MiyousheImages,
                    decode_image,
                )
                from zzz_od.miyoushe.item_images import weapon_images

                disk = QNetworkDiskCache()
                disk.setCacheDirectory(str(ROOT / '.log/cache/miyoushe-images'))

                def load_picture(identity: int, url: str) -> None:
                    path = options.public_images / f'{identity}.png' if options.public_images else None
                    if path and path.is_file():
                        picture = decode_image(path.read_bytes())
                        if picture.isNull():
                            raise ValueError(f'无法解码示例图片 {identity}')
                        MiyousheImages.shared()._cache[url] = picture
                        return
                    device = disk.data(QUrl(url))
                    if device is not None:
                        picture = decode_image(bytes(device.readAll()))
                        if not picture.isNull():
                            MiyousheImages.shared()._cache[url] = picture
                        device.close()

                agents = []
                for identity, name in ((1011, '安比'), (1031, '妮可'), (1131, '苍角'), (1081, '比利'), (1191, '艾莲')):
                    url = f'https://act-webstatic.mihoyo.com/game_record/zzzv2/role_square_avatar/role_square_avatar_{identity}.png'
                    load_picture(identity, url)
                    agents.append({'id': identity, 'name': name, 'level': 60,
                                   'rarity': 'S' if identity == 1191 else 'A', 'icon_url': url})
                load_picture(14119, weapon_images()[14119])
                pools = {}
                for pool, kind, identity, name, day in (
                    ('GACHA_TYPE_CHARACTER_UP', '代理人', 1191, '艾莲', 5),
                    ('GACHA_TYPE_WEAPON_UP', '音擎', 14119, '深海访客', 4),
                ):
                    record = {'id': str(identity), 'item_id': identity, 'name': name, 'item_type': kind,
                              'time': f'2026-12-{day:02d}T10:00:00+08:00', 'rarity': 'S'}
                    pools[pool] = {'ok': True, 'data': {'records': [record], 'complete': False}}
                demo = window.chat_controller.miyoushe
                role = {'uid': '100000001', 'nickname': '绳匠 · 离线演示', 'region_name': '演示区服', 'level': 60}
                demo.snapshot = {'state': 'connected', 'selected_role': role, 'roles': [role]}
                demo.state, demo.status_text = 'connected', '离线演示数据 · 非实际账号'
                demo.notes = {'energy': {'current': 180, 'maximum': 240},
                              'engagement': {'current': 300, 'maximum': 400},
                              'bounty_commission': {'current': 1, 'maximum': 4},
                              'weekly_task': {'current': 2, 'maximum': 3},
                              'scratch_card': 'done', 'video_store': 'open'}
                demo.dashboard = {'sections': {
                    'profile': {'ok': True, 'data': {'active_days': 123, 'achievements': 456, 'agent_count': len(agents), 'bangboo_count': 12}},
                    'agents': {'ok': True, 'data': agents},
                    'gacha': {'ok': True, 'data': {'pools': pools}},
                }}
                demo.changed.emit()
                window.overview_interface.refresh_status()
                chat = window.chat_controller
                # 只替换界面读到的连接标志，无需提供或写入密钥。
                guards.enter_context(patch.object(type(chat), 'settings', new_callable=PropertyMock,
                                                   return_value={**chat.settings, 'has_key': True}))
                result = seed_report(ctx, runtime)
                seed_receipt(chat, runtime, result)
                pet = PetChatWindow(chat)
                pet.resize(640, 795)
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
                    # 对话内容区本身透明，直接从所属窗口取该区域，保留实际画布底色。
                    if target.isWindow():
                        image = target.grab()
                    else:
                        bounds = target.rect()
                        bounds.moveTopLeft(target.mapTo(window, bounds.topLeft()))
                        image = window.grab(bounds)
                    if image.isNull() or not image.save(str(output / f'{name}.png')):
                        raise OSError(f'页面截图失败：{name}')
                    sizes[name] = [target.width(), target.height()]

                settings = window.findChild(QWidget, 'app_setting_interface')
                if settings is None:
                    raise RuntimeError('找不到设置入口')
                extra_pages = (
                    ('accounts', window.accounts_interface), ('tools', window.tools_interface),
                    ('run', window.run_interface), ('settings', settings),
                )
                for theme in (Theme.LIGHT, Theme.DARK):
                    window.resize(1440, 960)
                    setTheme(theme)
                    suffix = theme.value.lower()
                    for name, page in (
                        ('overview', window.overview_interface), ('tasks', window.tasks_interface),
                        ('schedule', window.schedule_interface), *extra_pages,
                    ):
                        window.switchTo(page)
                        if name == 'tasks':
                            window.tasks_interface.tasks_page.select_task('charge_plan')
                            tasks = window.tasks_interface.tasks_page
                            tasks.category.setCurrentIndex(tasks.category.findText('已启用'))
                        elif name == 'schedule':
                            window.schedule_interface.by_time.setChecked(True)
                        elif name == 'settings':
                            settings.search.setText('分辨率')
                            settings.search.returnPressed.emit()
                            app.processEvents()
                            target = settings._located
                            if target is None or target.titleLabel.text() != '窗口尺寸' or not target.isVisible():
                                errors.append(f'搜索未定位到可编辑的窗口尺寸控件 {suffix}')
                        if name == 'run':
                            with demo_run(window.run_interface.run_page, result):
                                capture(f'readme-{name}-{suffix}')
                        else:
                            capture(f'readme-{name}-{suffix}')
                    window.switchTo(window.chat_interface)
                    pet.show()
                    app.processEvents()
                    window.chat_interface.receipt_button.click()
                    capture(f'readme-chat-receipt-{suffix}', window.chat_interface)
                    capture(f'readme-pet-receipt-{suffix}', pet)
                    detail = window.chat_interface.transcript.items[1].receipt
                    summary = pet.page.transcript.items[1].receipt
                    if detail is None or not detail.details.isVisible() or summary is None or summary.details.isVisible():
                        errors.append(f'主聊天与桌宠未分别展示明细和摘要：{suffix}')
                    pet.hide()
                    if options.check_layouts:
                        window.resize(1130, 768)
                        for name, page in (('overview', window.overview_interface), ('tasks', window.tasks_interface),
                                           ('schedule', window.schedule_interface), *extra_pages):
                            window.switchTo(page)
                            if name == 'run':
                                with demo_run(window.run_interface.run_page, result):
                                    capture(f'small-{name}-{suffix}')
                            else:
                                capture(f'small-{name}-{suffix}')
                if options.check_layouts:
                    demo.snapshot = {'state': 'not_logged_in'}
                    demo.status_text, demo.state = '未登录米游社', 'not_logged_in'
                    demo.notes, demo.dashboard = {}, {}
                    demo.changed.emit()
                    window.switchTo(window.overview_interface)
                    window.overview_interface.refresh_status()
                    capture('unbound')
            window.ctx.signal.start_onedragon = False
            window._force_exit = True
            window.close()
            app.processEvents()
    print(json.dumps({'sizes': sizes, 'errors': errors}, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
