"""固定模板的输入框、滑块和结果联动。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLabel, QSlider, QWidget

from zzz_od.ai.generative_ui.calculators import INPUT_LABELS, calculate
from zzz_od.ai.generative_ui.schema import REGISTRY
from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.controls import NumberInput
from zzz_od.gui.generative_ui.theme import plain_label


class CalculatorComponent(ComponentWidget):
    """只调用固定 Python 函数，模型不能提供公式代码。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        self.inputs: dict[str, QDoubleSpinBox] = {}
        self.sliders: dict[str, QSlider] = {}
        template = data['props']['template']
        schema = next(item for item in REGISTRY['calculator'].props['anyOf'] if item['properties']['template']['const'] == template)
        self._bounds: dict[str, Any] = schema['properties']['values']['properties']
        for identity, value in self.state['values'].items():
            self.flow.addWidget(plain_label(INPUT_LABELS[identity], self))
            spin = NumberInput(self)
            spin.setRange(self._bounds[identity]['minimum'], self._bounds[identity]['maximum'])
            spin.setDecimals(3)
            spin.setKeyboardTracking(False)
            spin.setValue(value)
            spin.setAccessibleName(INPUT_LABELS[identity])
            self.inputs[identity] = spin
            self.flow.addWidget(spin)
            slider = QSlider(Qt.Orientation.Horizontal, self)
            slider.setRange(0, 1000)
            slider.setAccessibleName(f'{INPUT_LABELS[identity]}滑块')
            self.sliders[identity] = slider
            self.flow.addWidget(slider)
            spin.valueChanged.connect(lambda value, key=identity: self._change(key, value))
            slider.valueChanged.connect(lambda value, key=identity: self._slide(key, value))
        self.unit: QComboBox = QComboBox(self)
        self.unit.addItem('分钟', 'default')
        self.unit.addItem('小时', 'hours')
        self.unit.setVisible(template in {'energy_recovery', 'time_budget'})
        self.unit.setAccessibleName('结果单位')
        self.flow.addWidget(self.unit)
        self.result: QLabel = plain_label('', self)
        font = self.result.font()
        font.setPointSizeF(22)
        font.setBold(True)
        self.result.setFont(font)
        self.formula: QLabel = plain_label('', self, secondary=True)
        self.flow.addWidget(self.result)
        self.flow.addWidget(self.formula)
        self.unit.currentIndexChanged.connect(self._unit_changed)
        self.sync_state()
        self.apply_theme()

    def _slider_maximum(self, key: str) -> float:
        return min(self._bounds[key]['maximum'], max(240.0 if key in {'current', 'maximum'} else 100.0,
            float(self.data['props']['values'][key]) * 3))

    def _slide(self, key: str, position: int) -> None:
        if not self._syncing:
            low = self._bounds[key]['minimum']
            self.inputs[key].setValue(low + position / 1000 * (self._slider_maximum(key) - low))

    def _change(self, key: str, value: float) -> None:
        if self._syncing:
            return
        state = deepcopy(self.state)
        state['values'][key] = value
        self.commit(state)
        self.sync_state()

    def _unit_changed(self) -> None:
        if self._syncing:
            return
        self.commit({**self.state, 'unit': self.unit.currentData()})
        self.sync_state()

    def sync_state(self) -> None:
        syncing = self._syncing
        self._syncing = True
        for key, value in self.state['values'].items():
            self.inputs[key].setValue(value)
            low = self._bounds[key]['minimum']
            self.sliders[key].setValue(round((value - low) / (self._slider_maximum(key) - low) * 1000))
        self.unit.setCurrentIndex(self.unit.findData(self.state['unit']))
        result = calculate(self.data['props']['template'], self.state['values'], self.state['unit'])
        self.result.setText(f'{result["value"]:g} {result["unit"]}')
        self.formula.setText(f'{result["formula"]}\n{result["assumptions"]}')
        self._syncing = syncing
