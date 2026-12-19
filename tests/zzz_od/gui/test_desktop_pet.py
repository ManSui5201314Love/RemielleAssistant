import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from zzz_od.gui.desktop_pet import DesktopPetManager


def test_pet_persistence_and_single_window(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / 'pet.json'
    manager = DesktopPetManager(config_path=path)
    assert not manager.restore()
    manager.show_pet(QPoint(-50000, -50000), 2)
    pet = manager.pet
    manager.show_pet()
    assert manager.pet is pet
    assert pet.isVisible()
    assert pet.mascot.current_pose() == 2
    assert pet.screen().availableGeometry().contains(pet.frameGeometry())
    manager.shutdown()
    assert not pet.isVisible()
    again = DesktopPetManager(config_path=path)
    assert again.restore()
    again.pet.close()
    assert not DesktopPetManager(config_path=path).restore()
    app.processEvents()

def test_options_size_and_return_signal(tmp_path):
    app = QApplication.instance() or QApplication([])
    manager = DesktopPetManager(config_path=tmp_path / 'options.json')
    manager.show_pet()
    calls = []
    manager.return_to_assistant.connect(lambda: calls.append(True))
    manager.return_to_assistant.emit()
    assert calls == [True]
    manager.set_size(300)
    assert manager.pet.mascot._size == 300
    manager.set_option('walking', True)
    assert manager.pet.walk_timer.isActive()
    manager.set_option('auto_restore', False)
    manager.shutdown()
    assert not manager.pet.walk_timer.isActive()
    assert not DesktopPetManager(config_path=manager.config_path).restore()
    app.processEvents()


def test_invalid_config_is_ignored(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / 'broken.json'
    path.write_text('{broken', encoding='utf-8')
    manager = DesktopPetManager(config_path=path)
    assert not manager.restore()
    manager.show_pet()
    manager.pet.close()
    app.processEvents()

def test_drag_outside_requests_pet_without_click(tmp_path):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from zzz_od.gui.widgets.remielle_mascot import RemielleMascot
    app = QApplication.instance() or QApplication([])
    widget = RemielleMascot()
    widget.show()
    app.processEvents()
    requested, clicks = [], []
    widget.desktopPetRequested.connect(lambda x, y, pose: requested.append((x, y, pose)))
    widget.clicked.connect(lambda: clicks.append(True))
    start = widget.mapToGlobal(QPoint(20, 20))
    end = start + QPoint(2000, 0)
    widget.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(20, 20), QPointF(start), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    widget.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, QPointF(2020, 20), QPointF(end), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    widget.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(2020, 20), QPointF(end), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    assert requested == [(end.x(), end.y(), 0)]
    assert clicks == []
    assert widget._clicks == 0
    widget.close()

def test_save_failure_preserves_file_and_reports(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / 'pet.json'
    manager = DesktopPetManager(config_path=path)
    manager.show_pet()
    original = path.read_bytes()
    errors = []
    manager.errorOccurred.connect(errors.append)
    def fail_replace(self, target):
        raise PermissionError('test blocked')
    monkeypatch.setattr(type(path), 'replace', fail_replace)
    manager.state['walking'] = True
    assert manager.save() is False
    assert path.read_bytes() == original
    assert len(errors) == 1
    assert list(tmp_path.iterdir()) == [path]
    manager.stop()
    app.processEvents()


@pytest.mark.parametrize('reduced_motion', [False, True])
def test_reopen_respects_system_motion_preference(tmp_path, monkeypatch, reduced_motion):
    from PySide6.QtGui import QMovie

    from zzz_od.gui.widgets import remielle_mascot

    monkeypatch.setattr(remielle_mascot, 'reduce_motion', lambda: reduced_motion)
    app = QApplication.instance() or QApplication([])
    manager = DesktopPetManager(config_path=tmp_path / 'pet.json')
    manager.show_pet()
    manager.pet.close()
    manager.show_pet()
    app.processEvents()
    movie = manager.pet.mascot._movie
    if reduced_motion:
        assert movie.state() != QMovie.MovieState.Running
        assert not movie.currentPixmap().isNull()
    else:
        assert movie.state() == QMovie.MovieState.Running
    manager.shutdown()

def test_read_failure_reports_after_connection(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / 'pet.json'
    path.write_text('broken', encoding='utf-8')
    manager = DesktopPetManager(config_path=path)
    errors = []
    manager.errorOccurred.connect(errors.append)
    assert not manager.restore()
    assert len(errors) == 1
    assert '读取失败' in errors[0]
    manager.restore()
    assert len(errors) == 1
    app.processEvents()


def test_missing_screen_does_not_crash(tmp_path, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    app = QApplication.instance() or QApplication([])
    manager = DesktopPetManager(config_path=tmp_path / 'pet.json')
    monkeypatch.setattr(QGuiApplication, 'screenAt', lambda position: None)
    monkeypatch.setattr(QGuiApplication, 'primaryScreen', lambda: None)
    assert manager.clamp(QPoint(200, 300)) == QPoint(0, 0)
    app.processEvents()
