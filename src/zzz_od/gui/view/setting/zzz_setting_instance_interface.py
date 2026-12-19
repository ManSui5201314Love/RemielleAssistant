from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from qfluentwidgets import InfoBar

from one_dragon.base.config.one_dragon_config import OneDragonInstance
from one_dragon.base.operation.one_dragon_context import OneDragonContext
from one_dragon_qt.view.setting.setting_instance_interface import (
    SettingInstanceInterface,
)
from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.gui.view.setting.settings_rows import style_rows

if TYPE_CHECKING:
    from zzz_od.gui.services.chat_controller import ChatController


class ZSettingInstanceInterface(SettingInstanceInterface):
    account_edited = Signal()

    def __init__(self, ctx: OneDragonContext, parent=None,
                 miyoushe: MiyousheController | None = None, chat: ChatController | None = None) -> None:
        self.ctx: OneDragonContext = ctx
        self.miyoushe: MiyousheController | None = miyoushe
        self.chat: ChatController | None = chat

        SettingInstanceInterface.__init__(
            self,
            ctx=ctx,
            parent=parent
        )

        if miyoushe is not None:
            miyoushe.changed.connect(self._update_names)

    def _init_content_widget(self) -> None:
        super()._init_content_widget()
        style_rows(self.account_group)
        style_rows(self.config_group)
        self._update_names()

    def on_interface_shown(self) -> None:
        super().on_interface_shown()
        self._update_names()

    def on_interface_hidden(self) -> None:
        if self._init and self.game_password_opt.toggle_button.isChecked():
            self.game_password_opt.toggle_button.click()
        super().on_interface_hidden()

    def _update_names(self) -> None:
        if not hasattr(self, 'instance_card_list'):
            return
        current = self.ctx.current_instance_idx
        role = {}
        if self.miyoushe is not None and self.miyoushe.account == current:
            role = self.miyoushe.snapshot.get('selected_role') or {}
        for card in self.instance_card_list:
            card.check_active(current)
            instance = card.instance
            default_name = instance.name == f'{instance.idx:02d}'
            alias = '' if default_name else instance.name
            nickname = role.get('nickname') if instance.active else ''
            card.instance_name_input.setPlaceholderText(nickname or '添加备注')
            if instance.active:
                name = nickname or alias
                self.config_group.titleLabel.setText(f'{name} 的游戏设置' if name else '游戏设置')
            elif default_name:
                card.instance_name_input.setPlaceholderText(f'未命名账号 {instance.idx}')

    def _on_instance_changed(self, instance: OneDragonInstance) -> None:
        super()._on_instance_changed(instance)
        self._update_names()
        self.account_edited.emit()

    def _busy(self) -> bool:
        if getattr(getattr(self.ctx, 'run_context', None), 'is_busy', False):
            InfoBar.warning('正在运行任务', '请等任务结束后再管理账号。', parent=self)
            return True
        return False

    def _on_instance_active(self, idx: int) -> None:
        if self._busy() or idx == self.ctx.current_instance_idx:
            return
        if any(instance.idx == idx for instance in self.ctx.one_dragon_config.instance_list):
            super()._on_instance_active(idx)
            self._update_names()

    def _on_add_clicked(self) -> None:
        if not self._busy():
            super()._on_add_clicked()

    def _on_instance_delete(self, idx: int) -> None:
        # 确认框打开期间可能触发定时任务或切换账号，清理凭据前重新核对。
        if getattr(self.ctx, 'current_instance_idx', None) == idx or self._busy():
            return
        instances = self.ctx.one_dragon_config.instance_list
        if len(instances) <= 1 or not any(instance.idx == idx for instance in instances):
            return
        if self.chat is not None and not self.chat.remove_account_data(idx):
            InfoBar.error('未能删除账号', self.chat.status_text, parent=self)
            return
        if self.miyoushe is not None and not self.miyoushe.remove_account_binding(idx):
            message = '米游社本地绑定未能清除。请检查配置目录权限后重试，账号条目已保留。'
            if self.chat is not None:
                message += '已清理的 AI 数据不会恢复。'
            InfoBar.error('未能删除账号', message, parent=self)
            return
        super()._on_instance_delete(idx)
