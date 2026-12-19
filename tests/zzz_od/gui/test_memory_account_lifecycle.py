"""删除账号后复用编号，不能继承之前的记忆和会话。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication

from one_dragon.base.config.one_dragon_config import OneDragonConfig
from one_dragon.utils import os_utils
from zzz_od.gui.services.chat_controller import ChatController, Turn
from zzz_od.gui.view.setting.zzz_setting_instance_interface import (
    ZSettingInstanceInterface,
)


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    config = OneDragonConfig()
    config.create_new_instance(True)
    config.create_new_instance(False)
    host = ChatController(SimpleNamespace(current_instance_idx=1, one_dragon_config=config), SimpleNamespace(), root=tmp_path / 'config')
    host.memory_store.remember(2, kind='preference', topic='饮品', text='旧账号喜欢红茶',
        source={'conversation_id': 'a' * 32, 'message_index': 0, 'quote': '旧账号喜欢红茶'},
        expected_revision=host.memory_store.snapshot(2)['revision'])
    conversation = host.store.create(2)
    host.store.append(2, conversation['id'], 'user', '旧账号的私人消息')
    yield host, app, config
    host._turn = None
    host.shutdown()
    app.processEvents()


def test_account_reuse_cannot_inherit_memory_or_history(accounts):
    host, app, config = accounts
    widget = ZSettingInstanceInterface(host.ctx, chat=host)
    widget._refresh_content_widget = Mock()
    notes = host.store.root / '02' / 'my-notes.txt'
    notes.write_text('用户自行放置的文件', encoding='utf-8')
    widget._on_instance_delete(2)
    assert config.create_new_instance(False).idx == 2
    assert host.memory_store.snapshot(2)['entries'] == []
    assert host.store.list(2) == []
    assert notes.read_text(encoding='utf-8') == '用户自行放置的文件'
    widget.close()


def test_failed_memory_cleanup_keeps_account_and_conversations(accounts, monkeypatch):
    host, app, config = accounts
    widget = ZSettingInstanceInterface(host.ctx, chat=host)
    widget._refresh_content_widget = Mock()
    monkeypatch.setattr('zzz_od.gui.view.setting.zzz_setting_instance_interface.InfoBar.error', Mock())
    host.memory_store.clear = Mock(side_effect=OSError('fixture denied'))
    widget._on_instance_delete(2)
    assert [item.idx for item in config.instance_list] == [1, 2]
    assert len(host.store.list(2)) == 1
    widget.close()


def test_account_cleanup_waits_for_active_chat_to_finish(accounts):
    host, app, config = accounts
    host._turn = Turn('offline-turn', 1, 'a' * 32, 0)
    assert not host.remove_account_data(2)
    assert len(host.memory_store.snapshot(2)['entries']) == 1
    assert len(host.store.list(2)) == 1
