"""账号编号复用不能继承已删除账号的米游社绑定。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication

from one_dragon.base.config.one_dragon_config import OneDragonConfig
from one_dragon.utils import os_utils
from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.gui.view.setting.zzz_setting_instance_interface import (
    ZSettingInstanceInterface,
)
from zzz_od.miyoushe.models import Credentials, Role
from zzz_od.miyoushe.service import MiyousheService
from zzz_od.miyoushe.store import MiyousheStore


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    config = OneDragonConfig()
    config.create_new_instance(True)
    config.create_new_instance(False)
    service = MiyousheService(MiyousheStore(tmp_path / 'miyoushe'), Mock())
    controller = MiyousheController(service, 1)
    widget = ZSettingInstanceInterface(SimpleNamespace(one_dragon_config=config), miyoushe=controller)
    widget._refresh_content_widget = Mock()
    yield app, config, service, controller, widget
    controller.shutdown()
    widget.close()
    app.processEvents()


def bind(service, account):
    service.bind(account, Credentials('123456', 'a' * 32, {'ltoken': 'fixture-token'}),
                 [Role('100000001', 'prod_gf_cn', '测试角色', '官服', 60)])


def test_reused_account_number_does_not_inherit_deleted_binding(accounts):
    _, config, service, _, widget = accounts
    bind(service, 1)
    bind(service, 2)
    original = service.store.load(1)
    widget._on_instance_delete(2)
    assert config.create_new_instance(False).idx == 2
    assert service.snapshot(2)['state'] == 'not_logged_in'
    assert service.store.load(1) == original
    widget._refresh_content_widget.assert_called_once()


def test_failed_binding_cleanup_keeps_account_and_saved_login(accounts, monkeypatch):
    _, config, service, _, widget = accounts
    bind(service, 2)
    service.store.delete = Mock(side_effect=OSError('fixture permission failure'))
    error = Mock()
    monkeypatch.setattr('zzz_od.gui.view.setting.zzz_setting_instance_interface.InfoBar.error', error)
    widget._on_instance_delete(2)
    assert [account.idx for account in config.instance_list] == [1, 2]
    assert service.store.load(2) is not None
    widget._refresh_content_widget.assert_not_called()
    error.assert_called_once()


def test_current_account_deletion_cancels_late_login_without_restoring_binding(accounts):
    _, config, service, controller, widget = accounts
    bind(service, 1)
    controller._job, controller.action = 'late-confirmation', 'login'
    widget._on_instance_delete(1)
    assert controller._cancel.is_set()
    controller._on_finished('late-confirmation', {'action': 'login',
        'auth': Credentials('123456', 'a' * 32, {'ltoken': 'fixture-token'}),
        'roles': [Role('100000001', 'prod_gf_cn', '测试角色', '官服', 60)]})
    assert config.create_new_instance(False).idx == 1
    assert service.store.load(1) is None
    assert not controller.busy


def test_last_account_and_unknown_account_do_not_clear_credentials(accounts):
    _, config, service, controller, widget = accounts
    bind(service, 1)
    widget._on_instance_delete(99)
    widget._on_instance_delete(2)
    remove = Mock(wraps=controller.remove_account_binding)
    controller.remove_account_binding = remove
    widget._on_instance_delete(1)
    assert [account.idx for account in config.instance_list] == [1]
    assert service.store.load(1) is not None
    remove.assert_not_called()


def test_runtime_active_account_and_busy_task_are_checked_before_cleanup(accounts, monkeypatch):
    _, config, _, controller, widget = accounts
    widget.ctx.current_instance_idx = 1
    widget.ctx.run_context = SimpleNamespace(is_busy=False)
    widget.chat = Mock()
    controller.remove_account_binding = Mock()
    monkeypatch.setattr('zzz_od.gui.view.setting.zzz_setting_instance_interface.InfoBar.warning', Mock())
    widget._on_instance_delete(1)
    widget.ctx.run_context.is_busy = True
    widget._on_instance_delete(2)
    widget._on_instance_active(2)
    widget._on_add_clicked()
    widget.chat.remove_account_data.assert_not_called()
    controller.remove_account_binding.assert_not_called()
    assert [item.idx for item in config.instance_list] == [1, 2]


def test_account_alias_is_saved_once_on_commit_and_restored_if_blank(accounts):
    from one_dragon_qt.view.setting.setting_instance_interface import (
        InstanceSettingCard,
    )

    _, config, _, _, widget = accounts
    card = InstanceSettingCard(config.current_active_instance)
    widget.ctx.current_instance_idx = 1
    save = Mock(wraps=widget._on_instance_changed)
    card.changed.connect(save)
    assert not card.delete_btn.isEnabled()
    assert not card.instance_name_input.text()
    for value in ['测', '测试', ' 测试账号 ']:
        card.instance_name_input.setText(value)
    save.assert_not_called()
    card.instance_name_input.editingFinished.emit()
    card.instance_name_input.editingFinished.emit()
    card.instance_name_input.setText('    ')
    card.instance_name_input.editingFinished.emit()
    assert card.instance_name_input.text() == '测试账号'
    assert OneDragonConfig().current_active_instance.name == '测试账号'
    save.assert_called_once()
    card.close()
