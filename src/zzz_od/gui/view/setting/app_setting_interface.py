"""分类设置页：复用原有设置实例，搜索仅影响显示。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ExpandSettingCard,
    FluentIcon,
    ListWidget,
    SearchLineEdit,
    SettingCard,
    SettingCardGroup,
)

from one_dragon_qt.view.setting.setting_env_interface import SettingEnvInterface
from one_dragon_qt.view.setting.setting_push_interface import SettingPushInterface
from one_dragon_qt.widgets.pivot_navi_interface import PivotNavigatorInterface
from zzz_od.context.zzz_context import ZContext
from zzz_od.gui.view.setting.remielle_appearance_interface import (
    RemielleAppearanceInterface,
)
from zzz_od.gui.view.setting.setting_game_interface import SettingGameInterface
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import apply_settings_skin, tone_colors


class AppSettingInterface(PivotNavigatorInterface):
    """沿用页面生命周期与路由，增加分类导航、说明和设置搜索。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        self.ctx: ZContext = ctx
        self._filtered: dict[QWidget, bool] = {}
        self._expanded: dict[ExpandSettingCard, bool] = {}
        super().__init__('app_setting_interface', '设置', FluentIcon.SETTING, parent)
        self.pivot.hide()
        self.v_box_layout.removeWidget(self.stacked_widget)
        self.v_box_layout.setContentsMargins(28, 24, 20, 16)
        self.v_box_layout.setSpacing(16)
        heading = RemiellePageHeader('设置', '按照你的习惯，安排这个小小的会客室。', 'SETTINGS', self)
        self.page_title = heading.title
        self.search: SearchLineEdit = SearchLineEdit(self)
        self.search.setPlaceholderText('搜索当前分类的设置')
        self.search.setMaximumWidth(240)
        self.search.setMinimumWidth(180)
        self.search.textChanged.connect(self._filter_settings)
        heading.add_action(self.search)
        self.v_box_layout.addWidget(heading)
        self.description: BodyLabel = BodyLabel('', self)
        self.description.setWordWrap(True)
        self.description.setTextColor(*tone_colors('violet'))
        self.v_box_layout.addWidget(self.description)
        self.empty_label: CaptionLabel = CaptionLabel('没有找到匹配项，试试其他关键词或分类。', self)
        self.empty_label.hide()
        self.v_box_layout.addWidget(self.empty_label)
        body = QHBoxLayout()
        body.setSpacing(12)
        self.sidebar: RemielleCard = RemielleCard(self)
        self.sidebar.setFixedWidth(170)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(8, 14, 8, 12)
        sidebar_layout.addWidget(CaptionLabel('设置分类', self.sidebar))
        self.categories: ListWidget = ListWidget(self.sidebar)
        self.categories.addItems(['游戏与操控', '环境与快捷键', '通知与推送', '主题与外观'])
        self.categories.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.categories.currentRowChanged.connect(self.stacked_widget.setCurrentIndex)
        sidebar_layout.addWidget(self.categories, 1)
        sidebar_layout.addWidget(CaptionLabel('修改后自动保存', self.sidebar))
        body.addWidget(self.sidebar)
        body.addWidget(self.stacked_widget, 1)
        self.v_box_layout.addLayout(body, 1)
        self.stacked_widget.currentChanged.connect(self._page_changed)
        self.categories.setCurrentRow(0)
        self._page_changed(0)

    def create_sub_interface(self) -> None:
        for page in (SettingGameInterface(self.ctx), SettingEnvInterface(self.ctx),
                     SettingPushInterface(self.ctx), RemielleAppearanceInterface(self.ctx)):
            self.add_sub_interface(page)

    def _restore_filter(self) -> None:
        for widget, visible in self._filtered.items():
            widget.setVisible(visible)
        for group, expanded in self._expanded.items():
            group.setExpand(expanded)
        self._filtered.clear()
        self._expanded.clear()

    def _page_changed(self, index: int) -> None:
        self._restore_filter()
        apply_settings_skin(self.sidebar)
        self.categories.blockSignals(True)
        self.categories.setCurrentRow(index)
        self.categories.blockSignals(False)
        descriptions = (
            '游戏基础、后台输入和按键映射。先检查游戏路径，再按实际输入方式调整。',
            '截图方式、下载连接和全局快捷键。不了解的选项可以保持默认。',
            '选择通知渠道并填写连接信息，使用原有测试按钮检查推送是否成功。',
            '深色与浅色均使用蕾米埃尔配色，语言和自定义背景继续沿用已有配置。',
        )
        self.description.setText(descriptions[index])
        page = self.stacked_widget.currentWidget()
        apply_settings_skin(page)
        self._filter_settings(self.search.text())

    def _filter_settings(self, text: str) -> None:
        """只筛选卡片，隐藏的开发选项和条件项不会被搜索重新打开。"""
        self._restore_filter()
        query = text.strip().casefold()
        self.empty_label.hide()
        if not query:
            return
        page = self.stacked_widget.currentWidget()
        matches = 0
        for card in page.findChildren(QWidget):
            if not isinstance(card, SettingCard | ExpandSettingCard):
                continue
            ancestor = card.parentWidget()
            nested = False
            while ancestor is not None and ancestor is not page:
                if isinstance(ancestor, SettingCard | ExpandSettingCard):
                    nested = True
                    break
                ancestor = ancestor.parentWidget()
            if nested:
                continue
            visible = not card.isHidden()
            self._filtered[card] = visible
            condition_visible = visible
            ancestor = card.parentWidget()
            while ancestor is not None and ancestor is not page:
                condition_visible = condition_visible and not ancestor.isHidden()
                ancestor = ancestor.parentWidget()
            labels = ' '.join(label.text() for label in card.findChildren(QLabel)).casefold()
            matched = condition_visible and all(word in labels for word in query.split())
            card.setVisible(matched)
            matches += int(matched)
            if matched and isinstance(card, ExpandSettingCard):
                self._expanded[card] = card.isExpand
                card.setExpand(True)
        for group in page.findChildren(SettingCardGroup):
            visible = not group.isHidden()
            self._filtered[group] = visible
            children = group.findChildren(QWidget)
            group.setVisible(visible and any(isinstance(child, SettingCard | ExpandSettingCard) and not child.isHidden() for child in children))
        self.empty_label.setVisible(matches == 0)

    def on_interface_shown(self) -> None:
        super().on_interface_shown()
        self._page_changed(self.stacked_widget.currentIndex())

    def on_interface_hidden(self) -> None:
        self._restore_filter()
        super().on_interface_hidden()
