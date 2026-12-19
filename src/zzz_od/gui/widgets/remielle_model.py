"""主页和桌宠共用的本地 PMX 衣橱。只有导入、切换或转向才在后台绘制一次。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from threading import Event

import numpy as np
from PySide6.QtCore import QObject, QPoint, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtWidgets import QFileDialog, QMenu, QWidget
from qfluentwidgets import isDarkTheme, qconfig

from one_dragon.utils.local_storage import atomic_write
from remielle_core.pmx import render


def load_texture(path: Path) -> np.ndarray:
    if not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('模型贴图文件无效或过大')
    reader = QImageReader(str(path))
    size = reader.size()
    if not size.isValid() or max(size.width(), size.height()) > 4096:
        raise ValueError('贴图尺寸无效或大于 4096')
    image = reader.read().convertToFormat(QImage.Format.Format_RGBA8888)
    if image.isNull() or image.size() != size:
        raise ValueError('无法解码模型贴图')
    return np.frombuffer(image.constBits(), dtype=np.uint8).reshape(size.height(), size.width(), 4).copy()


class Wardrobe(QObject):
    notice = Signal(str)
    _finished = Signal(object, object, object, str)

    def __init__(self, config: Path, parent: QObject) -> None:
        super().__init__(parent)
        self.config = config
        self.files = {}
        self.modes = {'home': 'off', 'pet': 'off'}
        self.targets = {}
        self.angles = {'home': 0, 'pet': 0}
        self._secret: dict[str, Path] = {}
        self._taps = {}
        self._unlocked = set()
        self._jobs = {}
        self._loader = QThreadPool(self)
        self._loader.setMaxThreadCount(1)
        self._finished.connect(self._complete, Qt.ConnectionType.QueuedConnection)
        qconfig.themeChangedFinished.connect(self.theme_changed)
        self.error = ''
        if config.exists():
            try:
                if config.stat().st_size > 16384:
                    raise ValueError()
                data = json.loads(config.read_text(encoding='utf-8'))
                if (data['version'] != 1 or not isinstance(data['files'], dict) or not isinstance(data['modes'], dict)
                        or set(data['files']) - {'white', 'black'}
                        or set(data['modes']) != set(self.modes)
                        or any(mode not in ('off', 'white', 'black', 'auto') for mode in data['modes'].values())
                        or any(not isinstance(p, str) or not Path(p).is_absolute() for p in data['files'].values())):
                    raise ValueError()
                self.files, self.modes = data['files'], data['modes']
            except (OSError, KeyError, ValueError, TypeError, AttributeError):
                self.error = '形象配置不可用，已使用原图。请在「形象」中重置。'

    def attach(self, view: str, target: QWidget, mascot: QWidget) -> None:
        self.targets[view] = target
        mascot.clicked.connect(lambda: self.tap(view))
        if self.error:
            self.notice.emit(self.error)
        self.refresh(view)

    def _slot(self, view: str) -> str:
        if self.modes[view] != 'auto':
            return self.modes[view]
        preferred = 'black' if isDarkTheme() else 'white'
        return preferred if preferred in self.files else next(iter(self.files), 'off')

    def theme_changed(self) -> None:
        for view in self.targets:
            if view not in self._secret and self.modes[view] == 'auto':
                self.refresh(view)

    def _save(self, files: dict, modes: dict, reset: bool = False) -> bool:
        if self.error and not reset:
            self.notice.emit(self.error)
            return False
        try:
            payload = {'version': 1, 'files': files, 'modes': modes}
            atomic_write(self.config, json.dumps(payload).encode('utf-8'))
        except OSError:
            self.notice.emit('形象设置保存失败，仍使用原来的设置。')
            return False
        self.files, self.modes, self.error = files, modes, ''
        return True

    def select(self, view: str, mode: str) -> None:
        if mode != 'off' and mode != 'auto' and mode not in self.files:
            return
        if self._save(self.files, {**self.modes, view: mode}):
            self._secret.pop(view, None)
            self.refresh(view)

    def forget(self, slot: str) -> None:
        files = {k: p for k, p in self.files.items() if k != slot}
        modes = {k: 'off' if not files or mode == slot else mode for k, mode in self.modes.items()}
        if self._save(files, modes):
            for view in self.targets:
                self.refresh(view)

    def reset(self) -> None:
        if self._save({}, {'home': 'off', 'pet': 'off'}, reset=True):
            self._secret.clear()
            for view in self.targets:
                self.refresh(view)

    def tap(self, view: str) -> None:
        count, last = self._taps.get(view, (0, 0))
        now = time.monotonic()
        count = count + 1 if now - last < 1.5 else 1
        if count == 6:
            self._unlocked.add(view)
            self.notice.emit('共犯，悄悄告诉你，形象菜单里多了一套衣服。')
        self._taps[view] = count, now
        if view in self._secret or self.modes[view] != 'off':
            if count % 3 == 0:
                self.turn(view)

    def turn(self, view: str) -> None:
        self.angles[view] = {0: 22, 22: -22}.get(self.angles[view], 0)
        self.refresh(view)

    def menu(self, view: str, widget: QWidget, point: QPoint) -> None:
        menu = QMenu(widget)
        self.populate(view, menu)
        menu.exec(point)
        menu.deleteLater()

    def populate(self, view: str, menu: QMenu) -> None:
        if self.error:
            menu.addAction('重置形象配置', self.reset)
            return
        for mode, title in (('off', '原版插画' if view == 'home' else '原版 GIF'),
                            ('auto', '跟随深浅色'), ('white', '白装'), ('black', '黑装')):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(self.modes[view] == mode and view not in self._secret)
            action.setEnabled(mode == 'off' or (bool(self.files) if mode == 'auto' else mode in self.files))
            action.triggered.connect(lambda checked=False, key=mode: self.select(view, key))
        if view in self._secret or self.modes[view] != 'off':
            menu.addAction('换个角度', lambda: self.turn(view))
        menu.addSeparator()
        for slot, title in (('white', '白装'), ('black', '黑装')):
            menu.addAction(f'导入{title} PMX…', lambda checked=False, key=slot: self.choose(view, key))
            if slot in self.files:
                menu.addAction(f'移除{title}引用', lambda checked=False, key=slot: self.forget(key))
        if view in self._unlocked:
            menu.addAction('夏日密约 · 临时试穿泳装…', lambda: self.choose(view, 'secret'))

    def choose(self, view: str, slot: str) -> None:
        filename = QFileDialog.getOpenFileName(self.targets[view], '选择解压后的模型，保留同目录贴图',
                                               '', 'MMD 模型 (*.pmx)')[0]
        if filename:
            self.refresh(view, (slot, Path(filename)))

    def refresh(self, view: str, importing: tuple[str, Path] | None = None) -> None:
        if view not in self.targets:
            return
        previous = self._jobs.pop(view, None)
        if previous:
            previous.set()
        if importing:
            slot, path = importing
            self.notice.emit('正在读取模型和贴图…')
        elif view in self._secret:
            slot, path = 'secret', self._secret[view]
        else:
            slot = self._slot(view)
            if slot not in self.files:
                self.targets[view].set_model(QPixmap())
                return
            path = Path(self.files[slot])
        event = self._jobs[view] = Event()
        angle = self.angles[view]

        def load() -> None:
            if event.is_set():
                return
            image = QImage()
            issue = ''
            try:
                pixels = render(path, load_texture, bust=view == 'home', angle=angle, cancelled=event.is_set)
                h, w = pixels.shape[:2]
                image = QImage(pixels.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
            except ValueError as error:
                issue = f'无法显示模型。{error}'
            except (OSError, MemoryError, RuntimeError, OverflowError):
                issue = '模型或贴图读取失败，请检查文件与目录。'
            if not event.is_set():
                self._finished.emit((view, importing), event, image, issue)

        self._loader.start(QRunnable.create(load))

    def _complete(self, job, event, image: QImage, issue: str) -> None:
        view, importing = job
        if self._jobs.get(view) is not event:
            return
        self._jobs.pop(view)
        if issue or image.isNull():
            if not importing:
                self.targets[view].set_model(QPixmap())
            self.notice.emit(issue or '模型没有可见内容。')
            return
        if importing:
            slot, path = importing
            if slot == 'secret':
                self._secret[view] = path
            else:
                files = {**self.files, slot: str(path)}
                preferred = 'black' if isDarkTheme() else 'white'
                mode = 'auto' if preferred == slot or len(files) == 1 else slot
                if not self._save(files, {**self.modes, view: mode}):
                    return
                self._secret.pop(view, None)
                for other in self.targets:
                    if other != view and self.modes[other] in ('auto', slot) and other not in self._secret:
                        self.refresh(other)
        self.targets[view].set_model(QPixmap.fromImage(image))
        if importing:
            self.notice.emit('临时试穿，重启后恢复。' if slot == 'secret' else '已切换形象。')
