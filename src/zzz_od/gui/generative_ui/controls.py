"""表单中的有限数字滑块，粗调与精确输入共享一个数值。"""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QSlider, QWidget


class NumberInput(QDoubleSpinBox):
    """保留数值精度，只省略显示中没有意义的末尾零。"""

    def textFromValue(self, value: float) -> str:
        text = self.locale().toString(value, 'f', self.decimals())
        point = self.locale().decimalPoint()
        return text.rstrip('0').rstrip(point) if point in text else text


class NumericSlider(QWidget):
    """滑块覆盖整个范围；超过滑块精度的值仍可用输入框精确填写。"""

    valueChanged = Signal(float)

    def __init__(self, minimum: float, maximum: float, step: float, parent: QWidget) -> None:
        super().__init__(parent)
        self.minimum: float = minimum
        self.maximum: float = maximum
        self.step: float = step
        self.slider: QSlider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, 10_000)
        self.spin: QDoubleSpinBox = NumberInput(self)
        self.spin.setDecimals(3)
        self.spin.setRange(minimum, maximum)
        self.spin.setSingleStep(step)
        self.spin.setKeyboardTracking(False)
        self.spin.setMaximumWidth(155)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.spin)
        self.setMinimumWidth(0)
        self.slider.valueChanged.connect(self._slide)
        self.spin.valueChanged.connect(self._number)
        self.spin.editingFinished.connect(lambda: self.valueChanged.emit(self.spin.value()))
        self.slider.sliderReleased.connect(lambda: self.valueChanged.emit(self.spin.value()))

    def setValue(self, value: float) -> None:
        with QSignalBlocker(self.slider), QSignalBlocker(self.spin):
            self.spin.setValue(value)
            self.slider.setValue(round((value - self.minimum) / (self.maximum - self.minimum) * 10_000))

    def _slide(self, position: int) -> None:
        value = self.maximum if position == 10_000 else min(self.maximum, self.minimum + round(
            position / 10_000 * (self.maximum - self.minimum) / self.step) * self.step)
        self.spin.setValue(value)

    def _number(self, value: float) -> None:
        with QSignalBlocker(self.slider):
            self.slider.setValue(round((value - self.minimum) / (self.maximum - self.minimum) * 10_000))
        self.valueChanged.emit(value)
