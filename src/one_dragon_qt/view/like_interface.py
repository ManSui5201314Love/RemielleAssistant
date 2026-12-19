from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    FluentIcon,
    HyperlinkCard,
    SubtitleLabel,
    TitleLabel,
)

from one_dragon.base.operation.one_dragon_env_context import OneDragonEnvContext
from one_dragon_qt.widgets.vertical_scroll_interface import VerticalScrollInterface
from zzz_od.branding import APP_VERSION


class LikeInterface(VerticalScrollInterface):

    def __init__(self, ctx: OneDragonEnvContext, parent=None):
        VerticalScrollInterface.__init__(self, object_name='like_interface',
                                         parent=parent, content_widget=None,
                                         nav_text_cn='关于与鸣谢', nav_icon=FluentIcon.INFO)
        self.ctx: OneDragonEnvContext = ctx

    def get_content_widget(self) -> QWidget:
        main_widget = QWidget()
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(20, 18, 20, 24)
        main_layout.setSpacing(14)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        main_layout.addWidget(TitleLabel(self.ctx.project_config.display_name, main_widget))
        main_layout.addWidget(BodyLabel(f'绝区零日常与战斗辅助 · {APP_VERSION}', main_widget))
        links = (
            (FluentIcon.HOME, '项目主页', '更新记录、源码和使用说明',
             self.ctx.project_config.github_homepage),
            (FluentIcon.HELP, '使用指南', '配置、日常任务和定时运行',
             self.ctx.project_config.quick_start_link),
            (FluentIcon.FEEDBACK, '反馈问题', '提交复现步骤、截图与运行日志',
             f'{self.ctx.project_config.github_homepage}/issues'),
        )
        for icon, title, content, url in links:
            main_layout.addWidget(HyperlinkCard(
                icon=icon, title=title, content=content, text='打开', url=url,
                parent=main_widget,
            ))
        main_layout.addSpacing(8)
        main_layout.addWidget(SubtitleLabel('开源致谢', main_widget))
        credits = BodyLabel(
            '感谢原始项目的开发者与贡献者提供自动化框架，感谢三月七小助手提供界面与调度设计参考。'
            '代码继续遵循原有开源许可；人物素材的来源与署名见仓库说明。',
            main_widget,
        )
        credits.setWordWrap(True)
        main_layout.addWidget(credits)
        references = (
            ('项目与贡献', '源码、版本记录与贡献方式',
             self.ctx.project_config.github_homepage),
            ('参考项目', '三月七小助手', 'https://github.com/moesnow/March7thAssistant'),
            ('许可与素材', '代码来源、人物素材与开源署名',
             f'{self.ctx.project_config.github_homepage}/blob/main/docs/ACKNOWLEDGEMENTS.md'),
        )
        for title, content, url in references:
            main_layout.addWidget(HyperlinkCard(
                icon=FluentIcon.LINK, title=title, content=content, text='打开',
                url=url, parent=main_widget,
            ))
        return main_widget
