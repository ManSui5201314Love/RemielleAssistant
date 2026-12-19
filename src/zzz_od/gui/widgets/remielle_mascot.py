"""蕾米埃尔看板娘，支持官方表情包和本地模型预览。"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QHideEvent,
    QKeyEvent,
    QMouseEvent,
    QMovie,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
    QShowEvent,
)
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import isDarkTheme

from one_dragon.utils.os_utils import get_work_dir
from zzz_od.gui.widgets.remielle_theme import skin_palette
from zzz_od.gui.widgets.remielle_visual_preferences import reduce_motion

# 与三月七小助手首页小人一致：70 毫秒压到底，再由弹簧弹回。
SQUASH_WIDTH, SQUASH_HEIGHT = 0.14, 0.22
PRESS_MS, BOUNCE_MS = 70, 660
SPRING_DAMPING, SPRING_STIFFNESS = 0.30, 700.0
SPRING_DECAY = SPRING_DAMPING * math.sqrt(SPRING_STIFFNESS)
SPRING_SPEED = math.sqrt(SPRING_STIFFNESS) * math.sqrt(1 - SPRING_DAMPING ** 2)
STRETCH = math.exp(-math.pi * SPRING_DECAY / SPRING_SPEED)

PRESS_CURVE = QEasingCurve(QEasingCurve.Type.BezierSpline)
PRESS_CURVE.addCubicBezierSegment(QPointF(0.4, 0.0), QPointF(0.2, 1.0), QPointF(1.0, 1.0))

# 连点这么多次换一张形象，六张轮完再从头来。
CLICKS_PER_SWITCH = 3
# 换形象时先从拉长状态开始回弹，切换看起来像蹦了一下而不是硬切。
SWITCH_STRETCH = -0.34
# 同时留几张 QMovie 的帧缓存：当前这张和最近点过的。
MOVIE_CACHE_LIMIT = 3
# 解帧的高清倍数上限，再高帧缓存会吃掉几十 MB。
MAX_PIXEL_RATIO = 1.5
SPRITE_SIZE = 232
DEFAULT_ASSET_DIR = 'assets/ui/remielle/official'


def squash_amount(elapsed: float, start: float = 0.0) -> float:
    """点击后 elapsed 毫秒的形变：1 是压到底，0 是原样，负数是弹起时拉长。"""
    if elapsed < PRESS_MS:
        return start + (1.0 - start) * PRESS_CURVE.valueForProgress(elapsed / PRESS_MS)
    if elapsed >= BOUNCE_MS:
        return 0.0
    t = (elapsed - PRESS_MS) / 1000
    swing = math.cos(SPRING_SPEED * t) + SPRING_DECAY / SPRING_SPEED * math.sin(SPRING_SPEED * t)
    return math.exp(-SPRING_DECAY * t) * swing


class RemielleMascot(QWidget):
    """连点三下换一张官方表情包，六张循环；每次点击都会压扁再弹回。"""

    dragStarted = Signal(int, int)
    dragMoved = Signal(int, int)
    dragFinished = Signal(int, int, int)
    desktopPetRequested = Signal(int, int, int)
    clicked = Signal()
    poseChanged = Signal(int)

    def __init__(
        self,
        parent: QWidget | None = None,
        asset_dir: Path | str | None = None,
        size: int = SPRITE_SIZE,
    ) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip('点击或按空格互动，三次切换表情；拖到窗口外打开桌宠')
        root = Path(get_work_dir()) / DEFAULT_ASSET_DIR if asset_dir is None else Path(asset_dir)
        self._poses: list[Path] = sorted(root.glob('*.gif')) if root.is_dir() else []
        self._size = max(64, size)
        self.model = QPixmap()
        self._index = 0
        self._press_position = None
        self._dragging = False
        self._clicks = 0
        self._movies: dict[int, QMovie] = {}
        self._movie: QMovie | None = None
        self._ratio = 0.0
        self._squash = 0.0
        self._squash_start = 0.0
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(float(BOUNCE_MS))
        self.animation.setDuration(BOUNCE_MS)
        self.animation.valueChanged.connect(self._advance)
        self._apply_geometry()
        self._bind(self._index)
        self.setAccessibleName('蕾米埃尔：点三下换一套表情')

    # --- 素材 -------------------------------------------------------------

    @property
    def pose_count(self) -> int:
        return len(self._poses)

    def current_pose(self) -> int:
        return self._index

    def set_pose(self, index: int) -> None:
        """外部直接跳到某张形象，同样带一次回弹。"""
        if not self._poses:
            return
        target = index % len(self._poses)
        if target == self._index:
            return
        self._index = target
        self._clicks = 0
        self._bind(target)
        self._bounce(SWITCH_STRETCH)
        self.poseChanged.emit(target)

    def _scaled_size(self) -> QSize:
        ratio = min(self.devicePixelRatioF() or 1.0, MAX_PIXEL_RATIO)
        side = max(1, round(self._size * ratio))
        return QSize(side, side)

    def _ensure_movie(self, index: int) -> QMovie | None:
        if not self._poses:
            return None
        movie = self._movies.get(index)
        if movie is not None:
            return movie
        movie = QMovie(str(self._poses[index]), parent=self)
        movie.setCacheMode(QMovie.CacheMode.CacheAll)
        movie.setScaledSize(self._scaled_size())
        movie.frameChanged.connect(self._on_frame)
        self._movies[index] = movie
        self._trim_movies(keep=index)
        return movie

    def _trim_movies(self, keep: int) -> None:
        while len(self._movies) > MOVIE_CACHE_LIMIT:
            for key in list(self._movies):
                if key == keep or key == self._index:
                    continue
                movie = self._movies.pop(key)
                movie.stop()
                movie.deleteLater()
                break
            else:
                break

    def set_model(self, image: QPixmap) -> None:
        self.model = image
        if image.isNull():
            self._bind(self._index)
        elif self._movie is not None:
            self._movie.stop()
        self.update()

    def _bind(self, index: int) -> None:
        if self._movie is not None and self._movie is not self._movies.get(index):
            self._movie.stop()
        movie = self._ensure_movie(index)
        self._movie = movie
        self._ratio = min(self.devicePixelRatioF() or 1.0, MAX_PIXEL_RATIO)
        if movie is None:
            return
        movie.jumpToFrame(0)
        if self.isVisible() and self.model.isNull() and not reduce_motion():
            movie.start()
        self.update()

    def _on_frame(self, frame: int) -> None:
        if self._movie is not None and self._movie.state() == QMovie.MovieState.Running and reduce_motion():
            self._movie.setPaused(True)
            self._movie.jumpToFrame(0)
            self.animation.stop()
            self._squash = 0.0
        self.update()

    # --- 形变与尺寸 -------------------------------------------------------

    def _apply_geometry(self) -> None:
        side_room = math.ceil(self._size * SQUASH_WIDTH / 2) + 2
        self.setFixedSize(self._size + 2 * side_room, math.ceil(self._size * (1 + SQUASH_HEIGHT)) + 2)

    def _scale(self) -> tuple[float, float]:
        return 1 + SQUASH_WIDTH * self._squash, 1 - SQUASH_HEIGHT * self._squash

    def bounce(self) -> None:
        """从当前形变继续弹，连点时不会跳帧。"""
        self._bounce(self._squash)

    def _bounce(self, start: float) -> None:
        if reduce_motion():
            self.animation.stop()
            self._squash = 0.0
            self.update()
            return
        self._squash_start = start
        self._squash = start
        self.animation.stop()
        self.animation.start()
        self.update()

    def _advance(self, elapsed: float) -> None:
        self._squash = squash_amount(elapsed, self._squash_start)
        self.update()

    # --- 事件 -------------------------------------------------------------

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        ratio = min(self.devicePixelRatioF() or 1.0, MAX_PIXEL_RATIO)
        if abs(ratio - self._ratio) > 0.01:
            # 换到另一块屏时帧是按旧比例解的，整批丢掉重解。
            for movie in self._movies.values():
                movie.stop()
                movie.deleteLater()
            self._movies.clear()
            self._bind(self._index)
            return
        if self.model.isNull() and self._movie is not None and self._movie.isValid() and not reduce_motion():
            self._movie.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self.releaseMouse()
        self._press_position = None
        self._dragging = False
        if self._movie is not None:
            self._movie.setPaused(True)
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        for movie in self._movies.values():
            movie.stop()
        super().closeEvent(event)

    def set_paused(self, paused: bool) -> None:
        if self._movie is not None:
            self._movie.setPaused(paused or reduce_motion())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self._activate()
            event.accept()
            return
        super().keyPressEvent(event)

    def _activate(self) -> None:
        """鼠标与键盘走同一表情切换路径，动画偏好不改变角色交互。"""
        self._clicks += 1
        if self._poses and self._clicks >= CLICKS_PER_SWITCH:
            self._clicks = 0
            self._index = (self._index + 1) % len(self._poses)
            self._bind(self._index)
            self._bounce(SWITCH_STRETCH)
            self.poseChanged.emit(self._index)
        else:
            self.bounce()
        self.clicked.emit()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_position = event.globalPosition().toPoint()
            self._dragging = False
            self.grabMouse()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = event.globalPosition().toPoint()
        if self._press_position is not None:
            if not self._dragging and (position - self._press_position).manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self.dragStarted.emit(self._press_position.x(), self._press_position.y())
            if self._dragging:
                self.dragMoved.emit(position.x(), position.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.releaseMouse()
            self._press_position = None
            if self._dragging:
                self._dragging = False
                position = event.globalPosition().toPoint()
                self.dragFinished.emit(position.x(), position.y(), self._index)
                if not self.window().frameGeometry().contains(position):
                    self.desktopPetRequested.emit(position.x(), position.y(), self._index)
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._activate()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        movie = self._movie
        if self.model.isNull() and movie is None:
            return
        frame = movie.currentPixmap() if self.model.isNull() else self.model
        if frame.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        if self.hasFocus():
            painter.setPen(QPen(QColor(skin_palette().violet), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 10, 10)
        painter.save()
        sx, sy = self._scale() if self.model.isNull() else (1., 1.)
        painter.translate(self.width() / 2, self.height() - 2)
        painter.scale(sx, sy)
        target = QRectF(-self._size / 2, -self._size, self._size, self._size)
        # 形象本身是白衣服，压在浅色壁纸上会糊掉，先垫一层柔光把它托起来。
        self._paint_glow(painter)
        painter.drawPixmap(target, frame, QRectF(frame.rect()))
        painter.restore()

    def _paint_glow(self, painter: QPainter) -> None:
        center = QPointF(0.0, -self._size * 0.44)
        radius = self._size * 0.60
        glow = QRadialGradient(center, radius)
        if isDarkTheme():
            inner, outer = QColor(0, 0, 0, 110), QColor(0, 0, 0, 0)
        else:
            inner, outer = QColor(255, 255, 255, 165), QColor(255, 255, 255, 0)
        glow.setColorAt(0.0, inner)
        glow.setColorAt(0.72, QColor(inner.red(), inner.green(), inner.blue(), inner.alpha() // 3))
        glow.setColorAt(1.0, outer)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
