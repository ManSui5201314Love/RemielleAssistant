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
    parser.add_argument('--output', type=Path, default=ROOT / '.github/image')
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
            target.write_bytes(subprocess.check_output(['git', 'show', f'HEAD:{name}'], cwd=ROOT))
        tracked_assets = subprocess.check_output(['git', 'ls-files', '-z', 'assets'], cwd=ROOT).decode().split('\0')
        for name in filter(None, tracked_assets):
            target = runtime / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        os_utils.set_work_dir(runtime)
        from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
        from zzz_od.context.zzz_context import ZContext
        from zzz_od.gui.app import AppWindow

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
                for app_id in ('coffee', 'scratch_card', 'video_store', 'engagement_reward', 'charge_plan'):
                    group.set_app_enable(app_id, True)
                for app_id in ('coffee', 'scratch_card'):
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
                disk = QNetworkDiskCache()
                disk.setCacheDirectory(str(ROOT / '.log/cache/miyoushe-images'))
                agents = []
                for identity, name in ((1011, '安比'), (1031, '妮可'), (1131, '苍角'), (1081, '比利')):
                    url = f'https://act-webstatic.mihoyo.com/game_record/zzzv2/role_square_avatar/role_square_avatar_{identity}.png'
                    device = disk.data(QUrl(url))
                    if device is not None:
                        picture = decode_image(bytes(device.readAll()))
                        if not picture.isNull():
                            MiyousheImages.shared()._cache[url] = picture
                        device.close()
                    agents.append({'id': identity, 'name': name, 'level': 60, 'rarity': 'A', 'icon_url': url})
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
                    'profile': {'ok': True, 'data': {'active_days': 123, 'achievements': 456, 'agent_count': 4, 'bangboo_count': 12}},
                    'agents': {'ok': True, 'data': agents},
                    'gacha': {'ok': True, 'data': {'pools': {}}},
                }}
                demo.changed.emit()
                window.overview_interface.refresh_status()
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
                        ('schedule', window.schedule_interface),
                    ):
                        window.switchTo(page)
                        if name == 'tasks':
                            window.tasks_interface.tasks_page.select_task('charge_plan')
                        capture(f'readme-{name}-{suffix}')
            window.ctx.signal.start_onedragon = False
            window._force_exit = True
            window.close()
            app.processEvents()
    print(json.dumps({'sizes': sizes, 'errors': errors}, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
