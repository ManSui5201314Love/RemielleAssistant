from qfluentwidgets import InfoBar

from one_dragon.base.operation.one_dragon_context import OneDragonContext
from one_dragon_qt.view.setting.setting_instance_interface import (
    SettingInstanceInterface,
)
from zzz_od.gui.services.miyoushe_controller import MiyousheController


class ZSettingInstanceInterface(SettingInstanceInterface):

    def __init__(self, ctx: OneDragonContext, parent=None,
                 miyoushe: MiyousheController | None = None) -> None:
        self.ctx: OneDragonContext = ctx
        self.miyoushe: MiyousheController | None = miyoushe

        SettingInstanceInterface.__init__(
            self,
            ctx=ctx,
            parent=parent
        )

    def _on_instance_delete(self, idx: int) -> None:
        instances = self.ctx.one_dragon_config.instance_list
        if len(instances) <= 1 or not any(instance.idx == idx for instance in instances):
            return
        if self.miyoushe is not None and not self.miyoushe.remove_account_binding(idx):
            InfoBar.error('未能删除账号', '米游社本地绑定未能清除。请检查配置目录权限后重试，账号已保留。', parent=self)
            return
        super()._on_instance_delete(idx)
