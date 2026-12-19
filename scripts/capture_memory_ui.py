"""在隔离账号捕获长期记忆管理界面，不读取真实聊天、凭据或设置。"""
from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setFontFamilies, setTheme

from zzz_od.gui.services.chat_controller import ChatController
from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    app = QApplication.instance() or QApplication([])
    for font in ('msyh.ttc', 'msyhbd.ttc'):
        QFontDatabase.addApplicationFont(f'C:/Windows/Fonts/{font}')
    setFontFamilies(['Microsoft YaHei', 'Microsoft YaHei UI', 'Segoe UI'])
    app.setFont(QFont('Microsoft YaHei', 10))
    target = ROOT / 'work/ui-preview/memory'
    target.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='remielle-memory-preview-', dir=ROOT / 'work') as folder:
        controller = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=Path(folder))
        for kind, topic, text in [('address', '示例称呼', '截图示例：喜欢共犯小姐这个称呼'),
                                   ('preference', '示例饮品', '截图示例：平时偏好无糖乌龙茶'),
                                   ('preference', '示例相处方式', '截图示例：希望直接表达看法，不用一味附和')]:
            controller.memory_store.remember(1, kind=kind, topic=topic, text=text,
                source={'conversation_id': 'a' * 32, 'message_index': 0, 'quote': '这是隔离截图用的虚构偏好，不是真实用户档案。'},
                expected_revision=controller.memory_store.snapshot(1)['revision'])
        page = RemielleChatInterface(controller)
        page.resize(920, 820)
        page.show()
        panel = page.memory_panel
        try:
            for theme in (Theme.LIGHT, Theme.DARK):
                setTheme(theme, save=False)
                panel.open_memory()
                panel.resize(640, 680)
                QTest.qWait(40)
                assert panel.grab().save(str(target / f'memory-{theme.value.lower()}.png'))
                panel.resize(390, 680)
                QTest.qWait(30)
                assert panel.grab().save(str(target / f'memory-narrow-{theme.value.lower()}.png'))
            assert controller.memory_snapshot()['entries'][0]['text'] == '截图示例：喜欢共犯小姐这个称呼'
            print('Captured four native memory views with isolated example data.')
        finally:
            panel.reject()
            page.close()
            controller.shutdown()
            app.processEvents()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
