"""产品安装界面：只组合现有安装控件，不改变下载、解包和安装步骤。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    HyperlinkButton,
    SubtitleLabel,
    TitleLabel,
)

from one_dragon.utils.os_utils import get_resource_path
from one_dragon_qt.view.installer_interface import InstallerInterface
from one_dragon_qt.view.source_config_interface import SourceConfigInterface
from zzz_od.branding import APP_ICON, APP_NAME, APP_VERSION
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin, tone_colors


class RemielleInstallBanner(RemielleCard):
    """安装流程共用的品牌欢迎区域。"""

    def __init__(self, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, hero=True)
        self.setMinimumHeight(176)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        icon = QLabel(self)
        icon.setPixmap(QIcon(get_resource_path('assets', 'ui', APP_ICON)).pixmap(QSize(88, 88)))
        icon.setFixedSize(88, 88)
        layout.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(8)
        caption = CaptionLabel(f'REMIELLE ASSISTANT   /   {APP_VERSION}', self)
        caption.setTextColor(*tone_colors('rose'))
        text.addWidget(caption)
        text.addWidget(TitleLabel(APP_NAME, self))
        description = BodyLabel(subtitle, self)
        description.setWordWrap(True)
        text.addWidget(description)
        layout.addLayout(text, 1)


class RemielleSourceConfigInterface(SourceConfigInterface):
    """保留地区、下载源与代理绑定，使用产品自己的引导页面。"""

    def get_links_widget(self) -> QWidget:
        """连接本产品的指南、源码和反馈入口。"""
        links = QWidget()
        layout = QHBoxLayout(links)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        repository = self.ctx.project_config.github_homepage.rstrip('/')
        self.help_btn = HyperlinkButton(f'{repository}/blob/main/docs/USER_GUIDE.md', '使用指南', links)
        self.github_btn = HyperlinkButton(repository, '源码仓库', links)
        self.feedback_btn = HyperlinkButton(f'{repository}/issues', '问题反馈', links)
        for button in (self.help_btn, self.github_btn, self.feedback_btn):
            layout.addWidget(button)
        return links

    def get_content_widget(self) -> QWidget:
        content = super().get_content_widget()
        layout = content.v_layout
        previous_title = layout.takeAt(0).widget()
        previous_title.deleteLater()
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(16)
        layout.insertWidget(0, RemielleInstallBanner('先选好下载地区，接下来的准备工作交给我。', content))
        self.confirm_btn.setText('下一步')
        apply_primary_skin(self.confirm_btn)
        self.confirm_btn.setToolTip('保存当前连接配置并进入安装')
        return content


class RemielleInstallerInterface(InstallerInterface):
    """安装事件和状态仍由原安装器处理，首页使用全新的产品布局。"""

    def create_basic_widget(self) -> QWidget:
        # 父类初始化安装卡、计时器和信号；下面只移动现有控件。
        previous = super().create_basic_widget()
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(18)
        layout.addWidget(RemielleInstallBanner('给日常留一份从容，现在为你准备小助手。', content))
        card = RemielleCard(content)
        actions = QVBoxLayout(card)
        actions.setContentsMargins(28, 24, 28, 24)
        actions.setSpacing(14)
        actions.addWidget(SubtitleLabel('准备好，即刻出发', card))
        description = BodyLabel('自动完成所需组件的安装。已有环境会继续使用，安装进度会在这里显示。', card)
        description.setWordWrap(True)
        actions.addWidget(description)
        button_row = QHBoxLayout()
        self.install_btn.setText('安装蕾米埃尔小助手')
        apply_primary_skin(self.install_btn)
        self.install_btn.setFixedSize(252, 48)
        font = self.install_btn.font()
        font.setPointSize(12)
        self.install_btn.setFont(font)
        button_row.addWidget(self.install_btn)
        self.advanced_btn.setText('自定义安装步骤')
        button_row.addWidget(self.advanced_btn)
        button_row.addStretch(1)
        actions.addLayout(button_row)
        actions.addWidget(self.progress_ring, 0, Qt.AlignmentFlag.AlignLeft)
        actions.addWidget(self.progress_label)
        self.progress_label.setWordWrap(True)
        actions.addWidget(self.log_display_label)
        self.log_display_label.setWordWrap(True)
        layout.addWidget(card)
        footer = QHBoxLayout()
        footer.addWidget(CaptionLabel(f'{APP_NAME}  {APP_VERSION}', content))
        footer.addStretch(1)
        footer.addWidget(HyperlinkButton(
            'https://github.com/ManSui5201314Love/RemielleAssistant/issues', '安装遇到问题', content))
        layout.addLayout(footer)
        layout.addStretch(1)
        # 所有状态控件都已由新布局接管，仅删除旧的展示容器。
        previous.deleteLater()
        return content
