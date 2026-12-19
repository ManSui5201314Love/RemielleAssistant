"""按原始生成顺序增量渲染，组件对象不随 Token、主题或宽度重建。"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from zzz_od.ai.generative_ui.tools import restore_document
from zzz_od.ai.generative_ui.validator import validate_component
from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.components.calculator import CalculatorComponent
from zzz_od.gui.generative_ui.components.chart import ChartComponent
from zzz_od.gui.generative_ui.components.checklist import ChecklistComponent
from zzz_od.gui.generative_ui.components.comparison import ComparisonComponent
from zzz_od.gui.generative_ui.components.dashboard import DashboardComponent
from zzz_od.gui.generative_ui.components.flowchart import FlowchartComponent
from zzz_od.gui.generative_ui.components.form import FormComponent
from zzz_od.gui.generative_ui.components.tabs import TabsComponent
from zzz_od.gui.generative_ui.components.timeline import TimelineComponent
from zzz_od.gui.generative_ui.theme import ResponsiveGrid, plain_label
from zzz_od.gui.widgets.chat_markdown import ChatMarkdown
from zzz_od.gui.widgets.remielle_theme import RemiellePalette, skin_palette

Factory = Callable[[dict[str, Any], dict[str, Any], QWidget | None], ComponentWidget]
RENDERERS: dict[str, Factory] = {
    'tabs': TabsComponent, 'chart': ChartComponent, 'calculator': CalculatorComponent,
    'form': FormComponent, 'checklist': ChecklistComponent, 'flowchart': FlowchartComponent,
    'timeline': TimelineComponent, 'comparison': ComparisonComponent, 'dashboard': DashboardComponent,
}


def create_component(data: dict[str, Any], state: dict[str, Any], parent: QWidget | None = None) -> ComponentWidget:
    """单一原生入口；没有 HTML、远程图片、网络或动作处理器。"""
    validate_component(data)
    return RENDERERS[data['type']](data, state, parent)


class UIContent(QWidget):
    """已完成的正文段和交互组；当前流式正文仍复用原来的控件。"""

    state_changed = Signal(str, object)
    form_submitted = Signal(str, object, bool)
    open_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cards: dict[str, ComponentWidget] = {}
        self.texts: list[ChatMarkdown] = []
        self.groups: list[ResponsiveGrid] = []
        self._blocks: list[dict[str, Any]] = []
        self._widgets: list[QWidget] = []
        self._response: str = ''
        self._fallbacks: list[QLabel] = []
        self._theme_palette: RemiellePalette | None = None
        self.flow: QVBoxLayout = QVBoxLayout(self)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.flow.setSpacing(16)
        self.setMinimumWidth(0)
        self.hide()

    def _clear(self) -> None:
        while self.flow.count():
            self.flow.takeAt(0).widget().deleteLater()
        self.cards.clear()
        self.texts.clear()
        self.groups.clear()
        self._blocks.clear()
        self._widgets.clear()
        self._fallbacks.clear()
        self._theme_palette = None

    def set_document(self, raw: dict[str, Any] | None, active_form: dict[str, str] | None = None) -> None:
        if raw is None:
            self._clear()
            self._response = ''
            self.hide()
            return
        document = restore_document(raw)
        blocks = document['blocks']
        if document['response_id'] != self._response or any(
                index < len(self._blocks) and (block['kind'] != self._blocks[index]['kind'] or
                    block['kind'] == 'components' and block != self._blocks[index]) for index, block in enumerate(blocks)):
            self._clear()
            self._response = document['response_id']
        for data in document['components']:
            identity = data['component_id']
            if identity not in self.cards:
                card = create_component(data, document['states'][identity], self)
                card.state_changed.connect(lambda key, value, response=document['response_id']:
                                           self._state_from_card(response, key, value))
                card.form_submitted.connect(self.form_submitted.emit)
                self.cards[identity] = card
                self._theme_palette = None
            else:
                self.cards[identity].set_state(document['states'][identity])
            request = active_form['id'] if active_form and active_form['response_id'] == self._response and active_form['component_id'] == identity else None
            self.cards[identity].set_active_form(request)
        for index, block in enumerate(blocks):
            if index >= len(self._widgets):
                if block['kind'] == 'text':
                    widget = ChatMarkdown(self)
                    font = widget.font()
                    font.setPointSizeF(13)
                    widget.setFont(font)
                    widget.anchorClicked.connect(self.open_requested.emit)
                    self.texts.append(widget)
                else:
                    widget = ResponsiveGrid([self.cards[identity] for identity in block['ids']], self,
                                            minimum_column=300, maximum_columns=2, vertical=block['layout'] == 'vertical')
                    self.groups.append(widget)
                self._widgets.append(widget)
                self.flow.addWidget(widget)
                self._theme_palette = None
            if block['kind'] == 'text' and (index >= len(self._blocks) or block != self._blocks[index]):
                self._widgets[index].document().setMarkdown(block['text'], QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        self._blocks = blocks
        if len(document['fallbacks']) != len(self._fallbacks):
            for label in self._fallbacks:
                self.flow.removeWidget(label)
                label.deleteLater()
            self._fallbacks = [plain_label(message, self, secondary=True) for message in document['fallbacks']]
            for label in self._fallbacks:
                self.flow.addWidget(label)
        self.setVisible(bool(blocks or self._fallbacks))
        self.apply_theme()

    def _state_from_card(self, response_id: str, component_id: str, state: dict[str, Any]) -> None:
        """旧控件 deleteLater 前的迟到信号不能套用新的账号或回复身份。"""
        if response_id == self._response:
            self.state_changed.emit(component_id, state)

    def text_content(self) -> list[str]:
        """复制与辅助读取只使用已经校验的段落。"""
        return [block['text'] for block in self._blocks if block['kind'] == 'text']

    def contains_tail(self, text: str) -> bool:
        return bool(text and self._blocks and self._blocks[-1]['kind'] == 'text' and self._blocks[-1]['text'].endswith(text))

    def apply_theme(self) -> None:
        palette = skin_palette()
        if palette == self._theme_palette:
            return
        self._theme_palette = palette
        for text in self.texts:
            text.setStyleSheet(f'QTextBrowser {{ color: {palette.text}; background: transparent; border: none; padding: 0; }}')
            text.document().setDefaultStyleSheet(f'p {{ margin-top: 0; margin-bottom: 8px; }} a {{ color: {palette.violet}; }}')
        for card in self.cards.values():
            card.apply_theme()
        for label in self._fallbacks:
            label.setStyleSheet(f'color: {palette.muted}; background: transparent;')
