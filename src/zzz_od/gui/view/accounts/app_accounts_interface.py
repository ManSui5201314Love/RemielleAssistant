from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFrame, QVBoxLayout
from qfluentwidgets import FluentIcon, ScrollArea

from one_dragon_qt.widgets.base_interface import BaseInterface
from one_dragon_qt.widgets.pivot_navi_interface import PivotNavigatorInterface
from zzz_od.context.zzz_context import ZContext
from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.gui.view.setting.zzz_setting_instance_interface import (
    ZSettingInstanceInterface,
)
from zzz_od.gui.widgets.miyoushe_dialog import MiyoushePanel
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import apply_control_skin

if TYPE_CHECKING:
    from zzz_od.gui.services.chat_controller import ChatController


class MiyousheInterface(BaseInterface):
    """账号管理复用聊天的扫码状态，不额外创建登录任务或存储。"""

    def __init__(self, controller: MiyousheController):
        super().__init__('miyoushe_account_interface', '米游社', FluentIcon.PEOPLE)
        self.panel: MiyoushePanel = MiyoushePanel(controller, self)
        scroll = ScrollArea(self)
        scroll.enableTransparentBackground()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.panel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.addWidget(scroll)

    def on_interface_shown(self) -> None:
        self.panel.controller.reload()

    def on_interface_hidden(self) -> None:
        self.panel.controller.cancel()


class AccountsInterface(PivotNavigatorInterface):

    def __init__(self,
                 ctx: ZContext,
                 parent=None,
                 miyoushe: MiyousheController | None = None, chat: ChatController | None = None) -> None:
        self.ctx: ZContext = ctx
        self.miyoushe: MiyousheController | None = miyoushe
        self.chat: ChatController | None = chat
        PivotNavigatorInterface.__init__(self, object_name='app_accounts_interface', parent=parent,
                                         nav_text_cn='账号与米游社', nav_icon=FluentIcon.PEOPLE)
        self.v_box_layout.setContentsMargins(28, 24, 28, 20)
        self.v_box_layout.setSpacing(14)
        self.v_box_layout.insertWidget(0, RemiellePageHeader(
            '账号与米游社', self))

    def on_interface_shown(self) -> None:
        super().on_interface_shown()
        apply_control_skin(self)

    def create_sub_interface(self):
        """
        创建下面的子页面
        :return:
        """
        self.local_accounts = ZSettingInstanceInterface(ctx=self.ctx, miyoushe=self.miyoushe, chat=self.chat)
        self.add_sub_interface(self.local_accounts)
        if self.miyoushe is not None:
            self.add_sub_interface(MiyousheInterface(self.miyoushe))
