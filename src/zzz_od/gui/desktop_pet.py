"""助手进程内的透明桌宠及原子配置存储。"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import QLabel, QMenu, QVBoxLayout, QWidget

from one_dragon.utils.os_utils import get_work_dir
from zzz_od.gui.widgets.remielle_mascot import RemielleMascot
from zzz_od.gui.widgets.remielle_model import Wardrobe
from zzz_od.gui.widgets.remielle_visual_preferences import reduce_motion


class DesktopPet(QWidget):
    """独立窗口；关闭表示用户不再自动恢复桌宠。"""

    def __init__(self, manager: DesktopPetManager) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.manager = manager
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.mascot = RemielleMascot(self, size=manager.state['size'])
        self.bubble = QLabel('蕾米埃尔在这里陪你。', self)
        self.bubble.setStyleSheet('background:#353345;color:white;border-radius:8px;padding:8px;')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.bubble)
        layout.addWidget(self.mascot)
        self.adjustSize()
        self.bubble.hide()
        self.bubble_timer = QTimer(self)
        self.bubble_timer.setSingleShot(True)
        self.bubble_timer.timeout.connect(self.bubble.hide)
        self.walk_timer = QTimer(self)
        self.walk_timer.setInterval(80)
        self.walk_timer.timeout.connect(self.walk)
        self.direction = 1
        self.drag_offset: QPoint | None = None
        self.mascot.dragStarted.connect(self.start_drag)
        self.mascot.dragMoved.connect(self.move_drag)
        self.mascot.dragFinished.connect(self.end_drag)
        self.mascot.clicked.connect(self.interact)
        self.mascot.poseChanged.connect(lambda _: self.manager.save())
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.mascot.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mascot.customContextMenuRequested.connect(
            lambda point: self.menu(self.mascot.mapTo(self, point)))

    def interact(self) -> None:
        self.say('蕾米埃尔在这里陪你。')

    def say(self, message: str) -> None:
        self.bubble.setTextFormat(Qt.TextFormat.PlainText)
        self.bubble.setWordWrap(True)
        self.bubble.setMaximumWidth(self.manager.state['size'])
        self.bubble.setText(message)
        self.bubble.show()
        self.bubble_timer.start(2500)

    def start_drag(self, x: int, y: int) -> None:
        self.drag_offset = QPoint(x, y) - self.pos()

    def move_drag(self, x: int, y: int) -> None:
        if self.drag_offset is not None:
            self.move(self.manager.clamp(QPoint(x, y) - self.drag_offset))

    def end_drag(self, x: int, y: int, pose: int) -> None:
        self.move_drag(x, y)
        self.drag_offset = None
        self.manager.save()

    def walk(self) -> None:
        if self.drag_offset is not None:
            return
        target = self.pos() + QPoint(self.direction * 2, 0)
        bounded = self.manager.clamp(target)
        if bounded != target:
            self.direction *= -1
        self.move(bounded)

    def menu(self, position: QPoint) -> None:
        menu = QMenu(self)
        self.manager.models.populate('pet', menu.addMenu('桌宠形象'))
        poses = menu.addMenu('切换动作')
        poses.setEnabled(self.mascot.model.isNull())
        for index in range(self.mascot.pose_count):
            poses.addAction(f'动作 {index + 1}', lambda i=index: self.mascot.set_pose(i))
        sizes = menu.addMenu('大小')
        for size in (128, 184, 232, 300):
            sizes.addAction(f'{size}', lambda s=size: self.manager.set_size(s))
        for title, key in [('始终置顶', 'topmost'), ('自由漫步', 'walking'), ('下次启动恢复', 'auto_restore')]:
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(self.manager.state[key])
            action.toggled.connect(lambda value, k=key: self.manager.set_option(k, value))
        pause = menu.addAction('暂停动画')
        pause.setEnabled(self.mascot.model.isNull())
        pause.setCheckable(True)
        pause.setChecked(self.mascot._movie is not None and self.mascot._movie.state().name == 'Paused')
        pause.toggled.connect(self.mascot.set_paused)
        menu.addAction('和蕾米埃尔聊聊', self.manager.talk_requested.emit)
        menu.addAction('返回助手', self.manager.return_to_assistant.emit)
        menu.addAction('关闭桌宠', self.close)
        menu.exec(self.mapToGlobal(position))
        menu.deleteLater()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.manager.state['enabled'] = False
        self.manager.save()
        self.manager.stop()
        super().closeEvent(event)


class DesktopPetManager(QObject):
    """主窗口持有管理器；退出调用 shutdown，启动调用 restore。"""

    return_to_assistant = Signal()
    talk_requested = Signal()
    errorOccurred = Signal(str)

    def __init__(self, parent: QObject | None = None, config_path: Path | None = None) -> None:
        super().__init__(parent)
        self.config_path = config_path or Path(get_work_dir()) / 'config' / 'remielle_desktop_pet.json'
        self.state: dict[str, int | bool] = {'size': 232, 'pose': 0, 'x': 100, 'y': 100,
                                            'topmost': True, 'walking': False,
                                            'auto_restore': True, 'enabled': False}
        self.pet: DesktopPet | None = None
        self.models = Wardrobe(self.config_path.with_name('remielle_models.json'), self)
        self._pending_error: str | None = None
        try:
            data = json.loads(self.config_path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                for key, default in self.state.items():
                    if type(data.get(key)) is type(default):
                        self.state[key] = data[key]
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            self._pending_error = f"桌宠配置读取失败，将使用默认设置：{error}"
            logging.getLogger(__name__).warning(self._pending_error)
        self.state['size'] = max(128, min(300, self.state['size']))

    def clamp(self, position: QPoint) -> QPoint:
        screen = QGuiApplication.screenAt(position) or QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(0, 0)
        area = screen.availableGeometry()
        size = self.pet.size() if self.pet else None
        width, height = (size.width(), size.height()) if size else (300, 360)
        return QPoint(max(area.left(), min(position.x(), area.right() - width + 1)),
                      max(area.top(), min(position.y(), area.bottom() - height + 1)))

    def show_pet(self, position: QPoint | None = None, pose: int | None = None) -> None:
        if self.pet is None:
            self.pet = DesktopPet(self)
            self.models.notice.connect(self.pet.say)
            self.models.attach('pet', self.pet.mascot, self.pet.mascot)
        self.pet.mascot.set_pose(self.state['pose'] if pose is None else pose)
        self.pet.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.state['topmost'])
        self.pet.move(self.clamp(position or QPoint(self.state['x'], self.state['y'])))
        self.pet.show()
        if self.pet.mascot.model.isNull() and self.pet.mascot._movie is not None and not reduce_motion():
            self.pet.mascot._movie.start()
        self.pet.walk_timer.start() if self.state['walking'] else self.pet.walk_timer.stop()
        self.state['enabled'] = True
        self.save()

    def set_option(self, key: str, value: bool) -> None:
        self.state[key] = value
        self.show_pet(self.pet.pos())

    def set_size(self, size: int) -> None:
        self.state['size'] = max(128, min(300, size))
        self.pet.mascot._size = self.state['size']
        self.pet.mascot._apply_geometry()
        for movie in self.pet.mascot._movies.values():
            movie.setScaledSize(self.pet.mascot._scaled_size())
        self.pet.adjustSize()
        self.pet.move(self.clamp(self.pet.pos()))
        self.save()

    def _report_error(self, message: str) -> None:
        logging.getLogger(__name__).warning(message)
        self.errorOccurred.emit(message)

    def save(self) -> bool:
        if self.pet is not None:
            self.state.update(x=self.pet.x(), y=self.pet.y(), pose=self.pet.mascot.current_pose())
        temporary: Path | None = None
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=self.config_path.parent,
                                             prefix=f'.{self.config_path.name}.',
                                             suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(self.state, stream)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.config_path)
            return True
        except OSError as error:
            self._report_error(f'桌宠设置保存失败，之前的设置已保留：{error}')
            return False
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError as error:
                    self._report_error(f'桌宠临时配置清理失败：{error}')

    def restore(self) -> bool:
        if self._pending_error is not None:
            self.errorOccurred.emit(self._pending_error)
            self._pending_error = None
        if self.state['enabled'] and self.state['auto_restore']:
            self.show_pet()
            return True
        return False

    def stop(self) -> None:
        if self.pet:
            self.pet.walk_timer.stop()
            self.pet.bubble_timer.stop()
            self.pet.mascot.animation.stop()
            for movie in self.pet.mascot._movies.values():
                movie.stop()
            self.pet.hide()

    def shutdown(self) -> None:
        self.save()
        self.stop()
