"""执行审计与每日完成记录相互独立。"""
import json

import pytest

from one_dragon.base.operation.application import execution_history as history_module
from one_dragon.base.operation.application.execution_history import ExecutionHistory


def test_legacy_report_without_process_identity_recovers_as_interrupted(tmp_path):
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    run_id = history.begin('one_dragon', 1, 'daily')
    history.task(run_id, 'charge_plan', 1, 'daily', 'blocked', '尚未添加计划')
    history.task(run_id, 'email', 1, 'daily', 'running', '')
    # 旧版记录没有进程身份；真正退出进程的恢复另由子进程测试验证。
    data = json.loads(path.read_text(encoding='utf-8'))
    data['runs'][0].pop('owner')
    path.write_text(json.dumps(data), encoding='utf-8')
    restarted = ExecutionHistory(path)
    report = restarted.snapshot()[0]
    assert report['state'] == 'interrupted'
    assert report['tasks'][0]['state'] == 'blocked'
    assert report['tasks'][1]['state'] == 'interrupted'
    assert report['finished_at']


def test_finish_and_retention_keep_account_isolation(tmp_path):
    history = ExecutionHistory(tmp_path / 'runs.json', limit=2)
    for idx in range(4):
        run_id = history.begin('email', idx, 'daily')
        history.task(run_id, 'email', idx, 'daily', 'succeeded', f'账号{idx}')
        history.finish(run_id, 'completed', '完成')
    reports = history.snapshot()
    assert [item['instance_idx'] for item in reports] == [3, 2]
    assert reports[0]['tasks'][0]['status'] == '账号3'
    reports[0]['tasks'].clear()
    assert history.snapshot()[0]['tasks']


def test_corrupt_report_is_preserved_and_never_silently_overwritten(tmp_path):
    path = tmp_path / 'runs.json'
    path.write_text('{broken', encoding='utf-8')
    history = ExecutionHistory(path)
    assert history.error
    with pytest.raises(ValueError):
        history.begin('email', 1, 'daily')
    assert path.read_text(encoding='utf-8') == '{broken'


def test_task_state_updates_one_entry_and_stop_closes_running_steps(tmp_path):
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    run_id = history.begin('one_dragon', 1, 'daily')
    history.task(run_id, 'email', 1, 'daily', 'running', '')
    history.task(run_id, 'email', 1, 'daily', 'succeeded', '已领取')
    history.task(run_id, 'scratch_card', 1, 'daily', 'running', '')
    history.finish(run_id, 'stopped', '用户停止')
    data = json.loads(path.read_text(encoding='utf-8'))
    tasks = data['runs'][0]['tasks']
    assert len(tasks) == 2
    assert [item['state'] for item in tasks] == ['succeeded', 'stopped']


def test_cached_snapshot_shows_own_updates_in_latest_first_order(tmp_path):
    history = ExecutionHistory(tmp_path / 'runs.json')
    first = history.begin('email', 1, 'daily')
    history.task(first, 'email', 1, 'daily', 'running', '正在领取')
    assert history.cached_snapshot()[0]['tasks'][0]['state'] == 'running'
    history.task(first, 'email', 1, 'daily', 'succeeded', '已领取')
    history.finish(first, 'completed', '本轮完成')
    second = history.begin('scratch_card', 2, 'daily')
    reports = history.cached_snapshot()
    assert [item['id'] for item in reports] == [second, first]
    assert reports[1]['state'] == 'completed'
    assert reports[1]['tasks'][0]['status'] == '已领取'


def test_cached_snapshot_returns_independent_nested_data(tmp_path):
    history = ExecutionHistory(tmp_path / 'runs.json')
    run_id = history.begin('email', 1, 'daily')
    history.task(run_id, 'email', 1, 'daily', 'succeeded', '原始结果')
    reports = history.cached_snapshot()
    reports[0]['tasks'][0]['status'] = '外部修改'
    reports[0]['owner']['pid'] = -1
    reports.clear()
    original = history.cached_snapshot()[0]
    assert original['tasks'][0]['status'] == '原始结果'
    assert original['owner']['pid'] > 0


def test_cached_snapshot_never_refreshes_locks_or_reads_disk(tmp_path, monkeypatch):
    history = ExecutionHistory(tmp_path / 'runs.json')
    run_id = history.begin('email', 1, 'daily')
    def forbidden(*args, **kwargs):
        raise AssertionError('缓存读取不得触发文件访问或刷新')
    with monkeypatch.context() as patch:
        patch.setattr(history, 'reload', forbidden)
        patch.setattr(history_module, 'file_lock', forbidden)
        patch.setattr(type(history.path), 'open', forbidden)
        patch.setattr(type(history.path), 'read_text', forbidden)
        patch.setattr(type(history.path), 'exists', forbidden)
        reports = history.cached_snapshot()
    assert reports[0]['id'] == run_id


def test_explicit_snapshot_loads_another_instances_new_report(tmp_path):
    path = tmp_path / 'runs.json'
    reader = ExecutionHistory(path)
    writer = ExecutionHistory(path)
    run_id = writer.begin('email', 1, 'daily')
    writer.finish(run_id, 'completed', '另一实例保存的结果')
    assert reader.cached_snapshot() == []
    reports = reader.snapshot()
    assert reports[0]['id'] == run_id and reports[0]['status'] == '另一实例保存的结果'
    assert reader.cached_snapshot() == reports


def test_cached_snapshot_keeps_unsaved_own_result_and_io_error(tmp_path, monkeypatch):
    history = ExecutionHistory(tmp_path / 'runs.json')
    run_id = history.begin('email', 1, 'daily')
    def fail_save():
        raise OSError('模拟磁盘写入失败')
    monkeypatch.setattr(history, '_save', fail_save)
    with pytest.raises(OSError):
        history.task(run_id, 'email', 1, 'daily', 'failed', '真实任务失败')
    error = history.error
    assert error
    assert history.cached_snapshot()[0]['tasks'][0]['status'] == '真实任务失败'
    assert history.error == error
