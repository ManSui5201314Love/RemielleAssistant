"""真实子进程验证报告共享、进程退出恢复，不初始化游戏或 Qt。"""
import multiprocessing
from collections.abc import Iterator
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path

import pytest

from one_dragon.base.operation.application import execution_history
from one_dragon.base.operation.application.execution_history import ExecutionHistory
from one_dragon.utils.file_lock import file_lock


def _child_run(path: str, connection: Connection) -> None:
    """在父进程明确放行前保持运行，建立可控的交错读写。"""
    history = ExecutionHistory(Path(path))
    run_id = history.begin('child', 2, 'daily')
    history.task(run_id, 'email', 2, 'daily', 'running', '领取中')
    connection.send(run_id)
    command = connection.recv()
    if command == 'finish':
        history.finish(run_id, 'completed', '子进程完成')
    connection.close()


def _many_runs(path: str, connection: Connection) -> None:
    """与父进程同时连续写入，覆盖锁竞争下的完整读改写。"""
    history = ExecutionHistory(Path(path))
    connection.send('ready')
    connection.recv()
    for index in range(10):
        run_id = history.begin(f'child{index}', 2, 'daily')
        history.finish(run_id, 'completed', f'child{index}')
    connection.close()


def _hold_lock(path: str, connection: Connection) -> None:
    """持有实际操作系统锁，直到被测试终止或显式放行。"""
    with file_lock(Path(path)):
        connection.send('locked')
        connection.recv()
    connection.close()


@pytest.fixture
def live_report(tmp_path: Path) -> Iterator[tuple[Path, str, Connection, BaseProcess]]:
    """用管道同步进程状态，测试退出时始终回收子进程。"""
    path = tmp_path / 'runs.json'
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=_child_run, args=(str(path), child))
    process.start()
    child.close()
    try:
        assert parent.poll(10), '子进程未能创建报告'
        run_id = parent.recv()
        yield path, run_id, parent, process
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)
        parent.close()
        process.close()


def test_reader_does_not_interrupt_live_process(live_report) -> None:
    path, run_id, _parent, _process = live_report

    history = ExecutionHistory(path)

    assert not history.error
    report = next(item for item in history.snapshot() if item['id'] == run_id)
    assert report['state'] == 'running'
    assert report['tasks'][0]['state'] == 'running'


def test_interleaved_process_writes_keep_both_reports(live_report) -> None:
    path, child_id, connection, process = live_report
    history = ExecutionHistory(path)
    parent_id = history.begin('parent', 1, 'daily')
    history.finish(parent_id, 'failed', '父进程结果')
    connection.send('finish')
    process.join(10)
    assert process.exitcode == 0

    reports = {item['id']: item for item in history.snapshot()}

    assert set(reports) == {parent_id, child_id}
    assert reports[parent_id]['state'] == 'failed'
    assert reports[child_id]['state'] == 'completed'


def test_exited_process_is_marked_interrupted_without_replay(live_report) -> None:
    path, run_id, connection, process = live_report
    connection.send('exit')
    process.join(10)
    assert process.exitcode == 0

    history = ExecutionHistory(path)

    assert len(history.snapshot()) == 1
    report = history.snapshot()[0]
    assert report['id'] == run_id
    assert report['state'] == 'interrupted'
    assert report['tasks'][0]['state'] == 'interrupted'


def test_retry_merges_unsaved_task_with_other_writers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    run_id = history.begin('parent', 1, 'daily')
    with monkeypatch.context() as patch:
        def fail_replace(*_args: object) -> None:
            raise PermissionError('临时文件占用')

        patch.setattr(execution_history.os, 'replace', fail_replace)
        with pytest.raises(PermissionError):
            history.task(run_id, 'email', 1, 'daily', 'failed', '真实任务失败')
    other = ExecutionHistory(path)
    other_id = other.begin('other', 2, 'daily')
    other.finish(other_id, 'completed', '另一个写入者')

    assert history.reload()

    assert not history.error
    reports = {item['id']: item for item in ExecutionHistory(path).snapshot()}
    assert set(reports) == {run_id, other_id}
    assert reports[run_id]['tasks'][0]['status'] == '真实任务失败'
    assert reports[other_id]['state'] == 'completed'


def test_next_write_recovers_after_temporary_disk_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    history = ExecutionHistory(tmp_path / 'runs.json')
    run_id = history.begin('email', 1, 'daily')
    with monkeypatch.context() as patch:
        def fail_replace(*_args: object) -> None:
            raise PermissionError('临时故障')

        patch.setattr(execution_history.os, 'replace', fail_replace)
        with pytest.raises(PermissionError):
            history.task(run_id, 'email', 1, 'daily', 'failed', '任务结果已知')

    history.finish(run_id, 'failed', '任务失败')

    assert not history.error
    report = ExecutionHistory(history.path).snapshot()[0]
    assert report['state'] == 'failed'
    assert report['tasks'][0]['status'] == '任务结果已知'


def test_retry_keeps_corrupt_file_until_user_repairs_it(tmp_path: Path) -> None:
    path = tmp_path / 'runs.json'
    path.write_text('{broken', encoding='utf-8')
    history = ExecutionHistory(path)

    assert not history.reload()
    assert path.read_text(encoding='utf-8') == '{broken'
    path.write_text('{"schema": 1, "runs": []}', encoding='utf-8')
    assert history.reload()
    run_id = history.begin('email', 1, 'daily')
    assert history.snapshot()[0]['id'] == run_id


def test_simultaneous_writers_preserve_all_results(tmp_path: Path) -> None:
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=_many_runs, args=(str(path), child))
    process.start()
    child.close()
    try:
        assert parent.poll(10)
        assert parent.recv() == 'ready'
        parent.send('start')
        for index in range(10):
            run_id = history.begin(f'parent{index}', 1, 'daily')
            history.finish(run_id, 'completed', f'parent{index}')
        process.join(10)
        assert process.exitcode == 0
        reports = history.snapshot()
        assert len(reports) == 20
        assert {report['status'] for report in reports} == {
            *(f'child{index}' for index in range(10)),
            *(f'parent{index}' for index in range(10)),
        }
        assert all(report['state'] == 'completed' for report in reports)
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)
        process.close()
        parent.close()


def test_file_lock_times_out_and_recovers_after_owner_is_terminated(tmp_path: Path) -> None:
    lock_path = tmp_path / 'runs.json.lock'
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=_hold_lock, args=(str(lock_path), child))
    process.start()
    child.close()
    try:
        assert parent.poll(10)
        assert parent.recv() == 'locked'
        with pytest.raises(TimeoutError), file_lock(lock_path, timeout=0.05):
            pytest.fail('不应取得另一个进程仍持有的锁')
        process.terminate()
        process.join(10)
        with file_lock(lock_path, timeout=0.2):
            assert lock_path.exists()
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)
        process.close()
        parent.close()


def test_retention_keeps_older_active_report(tmp_path: Path) -> None:
    history = ExecutionHistory(tmp_path / 'runs.json', limit=2)
    long_run = history.begin('long', 1, 'daily')
    for index in range(4):
        short = history.begin(f'short{index}', 2, 'daily')
        history.finish(short, 'completed', 'done')

    history.finish(long_run, 'failed', '长任务结束')

    reports = history.snapshot()
    assert len(reports) == 2
    assert next(report for report in reports if report['id'] == long_run)['state'] == 'failed'


@pytest.mark.parametrize('failure', ['lock', 'read'])
@pytest.mark.parametrize('action', ['task', 'finish'])
def test_result_is_retried_after_failure_before_shared_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, action: str,
) -> None:
    """拿锁或读取失败也须保留已知的业务结果，不能只重试写盘失败。"""
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    run_id = history.begin('daily', 1, 'daily')
    original = path.read_bytes()
    with monkeypatch.context() as patch:
        def unavailable(*_args: object) -> None:
            raise TimeoutError('临时锁竞争或读取失败')

        if failure == 'lock':
            patch.setattr(execution_history, 'file_lock', unavailable)
        else:
            patch.setattr(history, '_refresh', unavailable)
        with pytest.raises(TimeoutError):
            if action == 'task':
                history.task(run_id, 'email', 1, 'daily', 'succeeded', '实际已领取')
            else:
                history.finish(run_id, 'completed', '实际已完成')
        assert path.read_bytes() == original
        assert history.error

    other = ExecutionHistory(path)
    other_id = other.begin('other', 2, 'daily')
    other.finish(other_id, 'failed', '其他进程结果')
    assert history.reload()
    reports = {report['id']: report for report in ExecutionHistory(path).snapshot()}
    assert set(reports) == {run_id, other_id}
    assert reports[other_id]['status'] == '其他进程结果'
    if action == 'task':
        assert reports[run_id]['tasks'][0]['state'] == 'succeeded'
        assert reports[run_id]['tasks'][0]['status'] == '实际已领取'
    else:
        assert reports[run_id]['state'] == 'completed'
        assert reports[run_id]['status'] == '实际已完成'
