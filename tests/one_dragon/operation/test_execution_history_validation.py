"""报告损坏及磁盘错误不能被静默覆盖。"""
import json
from pathlib import Path

import pytest

from one_dragon.base.operation.application import execution_history
from one_dragon.base.operation.application.execution_history import ExecutionHistory


@pytest.mark.parametrize('mutation', ['missing_start', 'wrong_account', 'bad_task', 'bad_state', 'duplicate_id'])
def test_malformed_report_is_preserved(tmp_path: Path, mutation: str) -> None:
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    run_id = history.begin('email', 1, 'daily')
    history.task(run_id, 'email', 1, 'daily', 'succeeded', 'ok')
    history.finish(run_id, 'completed', 'ok')
    data = json.loads(path.read_text(encoding='utf-8'))
    report = data['runs'][0]
    if mutation == 'missing_start':
        del report['started_at']
    elif mutation == 'wrong_account':
        report['instance_idx'] = 'account'
    elif mutation == 'bad_task':
        del report['tasks'][0]['app_id']
    elif mutation == 'bad_state':
        report['state'] = 'pretend_completed'
    else:
        data['runs'].append(report.copy())
    path.write_text(json.dumps(data), encoding='utf-8')
    previous = path.read_bytes()
    restarted = ExecutionHistory(path)
    assert restarted.error
    assert not restarted.snapshot()
    with pytest.raises(ValueError):
        restarted.begin('email', 1, 'daily')
    assert path.read_bytes() == previous


def test_atomic_write_failure_is_visible_and_preserves_previous_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / 'runs.json'
    history = ExecutionHistory(path)
    run_id = history.begin('email', 1, 'daily')
    previous = path.read_bytes()

    def fail_replace(*_args: object) -> None:
        raise PermissionError('disk blocked')

    monkeypatch.setattr(execution_history.os, 'replace', fail_replace)
    with pytest.raises(PermissionError):
        history.task(run_id, 'email', 1, 'daily', 'failed', 'actual failure')
    assert history.error and 'disk blocked' in history.error
    assert path.read_bytes() == previous
    assert not list(tmp_path.glob('.runs-*.tmp'))
