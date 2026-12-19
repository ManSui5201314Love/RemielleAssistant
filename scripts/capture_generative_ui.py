"""隔离会话中的原生 Qt 截图；示例标明来源，不读取真实凭据、不联网。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace, TracebackType

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
from qfluentwidgets import Theme, setFontFamilies, setTheme

from zzz_od.ai.generative_ui.tools import UIStateManager
from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
from zzz_od.gui.generative_ui.renderer import create_component
from zzz_od.gui.services.chat_controller import ChatController
from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface
from zzz_od.gui.widgets.remielle_background import RemielleBackground
from zzz_od.gui.widgets.remielle_theme import skin_palette

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    """只写指定预览目录和程序自己创建的临时目录。"""
    app = QApplication.instance() or QApplication([])
    for font in ('msyh.ttc', 'msyhbd.ttc'):
        QFontDatabase.addApplicationFont(f'C:/Windows/Fonts/{font}')
    setFontFamilies(['Microsoft YaHei', 'Microsoft YaHei UI', 'Segoe UI'])
    app.setFont(QFont('Microsoft YaHei', 10))
    destination = ROOT / 'work' / 'ui-preview' / 'generative-ui'
    destination.mkdir(parents=True, exist_ok=True)
    examples = json.loads((ROOT / 'docs/examples/generative_ui.json').read_text(encoding='utf-8'))['examples']
    errors: list[str] = []
    captures: list[str] = []

    def capture_error(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        errors.append(kind.__name__)

    previous_hook = sys.excepthook
    sys.excepthook = capture_error
    try:
        with TemporaryDirectory(prefix='remielle-ui-', dir=ROOT / 'work') as directory:
            assert Path(directory).resolve().is_relative_to((ROOT / 'work').resolve())
            controller = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=Path(directory))
            controller.new_conversation()
            manager = UIStateManager('a' * 32)
            manager.append_text('当然可以，共犯小姐。先把队伍里的几个分工摆在一起，看起来会更清楚。')
            manager.add({**examples[0]['ui'], 'components': examples[0]['ui']['components'][:1]})
            manager.append_text('点选上面的分工就能查看说明。具体到你拥有的代理人，再结合米游社档案来讨论。')
            controller.store.append(1, controller.current_conversation_id, 'user', '给我讲讲队伍分工，想直观一点。')
            controller.store.append(1, controller.current_conversation_id, 'assistant', '点选上面的分工就能查看说明。具体到你拥有的代理人，再结合米游社档案来讨论。', ui=manager.document())
            controller.reload()
            main_window = QWidget()
            background = RemielleBackground(main_window)
            background.show()
            layout = QVBoxLayout(main_window)
            layout.setContentsMargins(0, 0, 0, 0)
            page = RemielleChatInterface(controller, main_window)
            layout.addWidget(page)
            main_window.resize(1160, 920)
            main_window.show()
            pet = PetChatWindow(controller)
            pet.resize(660, 800)
            pet.show()
            for theme in (Theme.LIGHT, Theme.DARK):
                setTheme(theme, save=False)
                QTest.qWait(60)
                page.transcript.scroll_to_latest()
                pet.page.transcript.scroll_to_latest()
                QTest.qWait(20)
                for name, widget in (('main', main_window), ('pet', pet)):
                    path = destination / f'{name}-{theme.value.lower()}.png'
                    assert widget.grab().save(str(path))
                    captures.append(path.name)
            # 两个真实视图共享同一控制器与会话状态。
            main_card = page.transcript.items[-1].ui_content.cards['roles']
            main_card.buttons[1].click()
            app.processEvents()
            assert pet.page.transcript.items[-1].ui_content.cards['roles'].state['selected'] == 'support'
            for example in examples:
                for data in example['ui']['components']:
                    for theme in (Theme.LIGHT, Theme.DARK):
                        setTheme(theme, save=False)
                        panel = create_component(data, {})
                        panel.setAutoFillBackground(True)
                        colors = panel.palette()
                        colors.setColor(QPalette.ColorRole.Window, QColor(skin_palette().canvas))
                        panel.setPalette(colors)
                        panel.resize(620, max(420, panel.sizeHint().height()))
                        panel.show()
                        QTest.qWait(20)
                        path = destination / f'{data["type"]}-{theme.value.lower()}.png'
                        assert panel.grab().save(str(path))
                        captures.append(path.name)
                        panel.close()
                        panel.deleteLater()
            main_window.close()
            pet.close()
            main_window.deleteLater()
            pet.deleteLater()
            controller.shutdown()
            app.processEvents()
    finally:
        sys.excepthook = previous_hook
    (destination / 'capture-report.json').write_text(json.dumps({'captures': captures, 'errors': errors}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'count': len(captures), 'errors': errors, 'destination': str(destination)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
