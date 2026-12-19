"""只在隔离临时目录测试，不调用用户程序。"""
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from zzz_od.ai.desktop_access import FOLDER_RIGHTS, DesktopAccess
from zzz_od.ai.desktop_tools import DesktopTools, definitions


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    # Windows 测试目录位于 AppData，模拟应用外的普通用户目录。
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    folder = tmp_path / '授权目录'
    folder.mkdir()
    access = DesktopAccess(tmp_path / 'config', tmp_path / 'install')
    grant = access.grant(folder, FOLDER_RIGHTS)
    access.save(1, (), (grant,))
    tools = DesktopTools(access, 1, (grant,))

    def call(op, ask=lambda req: True, **args):
        return tools.call('desktop_' + op, {'resource': grant.key, **args}, lambda: True, ask)

    return folder, access, grant, call


def test_full_lifecycle(fixture):
    folder, access, grant, call = fixture
    assert definitions(()) == []
    assert not access.snapshot(2)
    assert call('mkdir', path='队伍')['ok']
    assert call('create', path='队伍/记录.md', content='一\r\n二')['ok']
    assert not call('create', path='队伍/记录.md', content='覆盖')['ok']
    assert call('list', path='队伍')['items'] == ['记录.md']
    assert call('read', path='队伍/记录.md', offset=3)['content'] == '二'
    assert call('edit', path='队伍/记录.md', before='一', after='三')['ok']
    assert (folder / '队伍/记录.md').read_bytes() == '三\r\n二'.encode()
    if os.name == 'nt':
        assert call('move', path='队伍/记录.md', destination='测试.md')['ok']
        assert call('move', path='测试.md', destination='队伍/记录.md')['ok']
    assert not call('delete', path='队伍')['ok']
    denied = Mock(return_value=False)
    assert not call('delete', denied, path='队伍/记录.md')['ok']
    assert '不经过回收站' in denied.call_args.args[0].details
    assert call('delete', path='队伍/记录.md')['ok']
    assert not (folder / '队伍/记录.md').exists()
    access.end_session(1)
    assert not call('list')['ok']


@pytest.mark.parametrize('path', ['../test.txt', 'C:/test.txt', '\\\\host\\file.txt', 'a:stream.txt',
                                  'sub/../test.txt', 'sub\\..\\test.txt', '.git/file.txt', 'foo./a.txt',
                                  'test.exe', 'bad\nname.txt', '凭证.txt', '/test.txt', '密钥.json'])
def test_path_denied(fixture, path):
    _, _, _, call = fixture
    assert not call('create', path=path, content='x')['ok']


def test_changed_after_preview_and_revocation(fixture):
    folder, access, grant, call = fixture
    file = folder / '甲.txt'
    file.write_text('a')
    def change(req):
        file.write_text('b')
        return True
    assert not call('delete', change, path=file.name)['ok']
    assert file.read_text() == 'b'
    def revoke(req):
        access.clear(1)
        return True
    assert not call('edit', revoke, path=file.name, before='b', after='c')['ok']
    assert file.read_text() == 'b'


def test_hardlink_and_injection(fixture):
    folder, access, grant, call = fixture
    original = folder.parent / 'private.txt'
    original.write_text('other')
    (folder / 'notes.txt').hardlink_to(original)
    assert not call('read', path='notes.txt')['ok']
    assert not call('delete', path='notes.txt')['ok']
    assert not call('list', command='set')['ok']
    assert not call('list', offset=True)['ok']
    assert original.read_text() == 'other'
    assert call('list')['items'] == []


def test_independent_grants_and_always_confirm(fixture):
    folder, access, grant, call = fixture
    revised = access.grant(folder, ('list', 'create', 'delete'), automatic=True)
    access.save(1, (grant,), (revised,))
    tools = DesktopTools(access, 1, (revised,))
    assert not call('list')['ok']
    ask = Mock(return_value=False)
    args = {'path': 'a.txt', 'resource': revised.key}
    assert tools.call('desktop_create', dict(args, content='hello'), lambda: True, ask)['ok']
    assert not tools.call('desktop_read', args, lambda: True, ask)['ok']
    ask.assert_not_called()
    assert not tools.call('desktop_delete', args, lambda: True, ask)['ok']
    ask.assert_called_once()
    assert (folder / 'a.txt').exists()


def test_saved_grant_is_per_account_and_bad_data_denies(fixture, monkeypatch):
    folder, access, grant, call = fixture
    from zzz_od.ai import desktop_access
    monkeypatch.setattr(desktop_access, 'protect', lambda b: b[::-1])
    monkeypatch.setattr(desktop_access, 'unprotect', lambda b: b[::-1])
    revised = access.grant(folder, ('list',), remember=True)
    access.save(1, (grant,), (revised,))
    other = DesktopAccess(*access.private)
    assert other.snapshot(1) == (revised,)
    assert not other.snapshot(2)
    other._file(1).write_bytes(b'bad')
    with pytest.raises(ValueError):
        other.snapshot(1)
    other.clear(1)
    assert not other.snapshot(1)


def test_cancelled_scan_discards_results(fixture, monkeypatch):
    from zzz_od.ai import desktop_tools

    folder, access, _, call = fixture
    (folder / '不要回传.txt').write_text('demo')
    original = desktop_tools._list

    def revoke_after_listing(*args):
        result = original(*args)
        assert result['total'] == 1
        access.end_session(1)
        return result

    monkeypatch.setattr(desktop_tools, '_list', revoke_after_listing)
    result = call('list')
    assert not result['ok'] and 'items' not in result and '不要回传' not in str(result)


def test_atomic_create_never_overwrites_another_writer_or_leaves_partial_files(fixture, monkeypatch):
    folder, _, _, call = fixture
    dest = folder / '草稿.md'
    with monkeypatch.context() as patch:
        patch.setattr(os, 'fsync', Mock(side_effect=OSError('disk full')))
        assert not call('create', path=dest.name, content='半份草稿')['ok']
        assert not list(folder.iterdir())
    with monkeypatch.context() as patch:
        patch.setattr(os, 'fsync', lambda _: dest.write_text('someone else'))
        assert not call('create', path=dest.name, content='overwrite')['ok']
        assert dest.read_text() == 'someone else'
        assert list(folder.iterdir()) == [dest]


def test_only_allow_selected_exe_without_arguments(fixture, monkeypatch):
    folder, access, grant, call = fixture
    exe = folder / 'Demo.exe'
    exe.write_bytes(b'not a program')
    start = Mock()
    monkeypatch.setattr(os, 'startfile', start, raising=False)
    rule = access.grant(exe, ('launch',))
    access.save(1, (grant,), (rule,))
    tools = DesktopTools(access, 1, (rule,))
    args = {'resource': rule.key}
    assert not tools.call('desktop_launch', dict(args, args=['anything']), lambda: True, lambda r: True)['ok']
    assert tools.call('desktop_launch', args, lambda: True, lambda r: True)['ok']
    assert start.call_count == 1
    assert Path(start.call_args.args[0]).name.lower() == 'explorer.exe'
    assert start.call_args.args[1:] == ('open', f'"{exe}"')
    exe.write_bytes(b'changed program')
    assert not tools.call('desktop_launch', args, lambda: True, lambda r: True)['ok']
    assert start.call_count == 1
