"""执行报告的纯数据展示：真实终态、名称、原始原因和副本边界。"""
from __future__ import annotations

import importlib
from copy import deepcopy
from typing import Any

import pytest


def present(report: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    module = 'zzz_od.gui.services.execution_report_presenter'
    assert importlib.util.find_spec(module) is not None, '尚未实现纯数据报告转换器'
    return importlib.import_module(module).build_report_view(report, **kwargs)


def report(state: str = 'completed', states: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        'id': 'technical-report-id', 'app_id': 'kernel-root', 'instance_idx': 123,
        'group_id': 'kernel-group', 'state': state, 'status': '原始汇总原因',
        'started_at': '2026-12-11T10:00:00+08:00',
        'finished_at': '2026-12-11T10:01:05+08:00',
        'tasks': [
            {'app_id': f'kernel-task-{index}', 'instance_idx': 123,
             'group_id': 'kernel-group', 'state': status, 'status': f'原始逐项原因 {index}'}
            for index, status in enumerate(states)
        ],
    }


@pytest.mark.parametrize(('state', 'states', 'title'), [
    ('completed', ('succeeded', 'succeeded'), '运行已完成'),
    ('completed', ('succeeded', 'skipped'), '运行完成，部分任务已跳过'),
    ('completed', ('skipped', 'skipped'), '本轮任务均已跳过'),
    ('completed', ('succeeded', 'blocked'), '运行完成，部分任务未执行'),
    ('completed', ('blocked',), '本轮任务均未执行'),
    ('completed', ('disabled',), '本轮任务均未启用'),
    ('completed', ('succeeded', 'failed'), '运行失败'),
    ('completed', ('succeeded', 'interrupted'), '运行完成，部分任务未完成'),
    ('failed', ('succeeded',), '运行失败'),
    ('stopped', ('succeeded', 'stopped'), '运行已停止'),
    ('running', ('succeeded', 'running'), '正在运行'),
    ('not_started', (), '任务未启动'),
    ('interrupted', ('interrupted',), '运行意外中断'),
    ('future-state', (), '运行结果未知'),
])
def test_title_reflects_root_and_child_outcomes(state, states, title):
    result = present(report(state, states))
    assert result['title'] == title
    assert 'kernel-' not in result['title'] and '123' not in result['title']


def test_report_keeps_real_counts_names_reasons_without_private_fields():
    data = report(states=('succeeded', 'skipped', 'blocked', 'skipped'))
    data['owner'] = {'pid': 42, 'private': 'private-owner-sentinel'}
    data['private'] = 'private-root-sentinel'
    result = present(data, task_names={'kernel-root': '每日流程', 'kernel-task-0': '领取邮件'},
                     account_names={123: '日常账号'})
    assert set(result) == {'title', 'summary', 'duration', 'lines', 'tasks', 'counts'}
    assert result['counts'] == {'succeeded': 1, 'skipped': 2, 'blocked': 1}
    assert result['duration'] == '1 分 5 秒'
    assert result['tasks'][0]['name'] == '领取邮件'
    assert result['tasks'][0]['account_name'] == '日常账号'
    assert result['tasks'][1]['name'] == '未知任务'
    assert '每日流程' in result['lines'] and '领取邮件' in result['lines'] and '日常账号' in result['lines']
    assert '原始汇总原因' in result['lines']
    assert all(f'原始逐项原因 {index}' in result['lines'] for index in range(4))
    assert not any(value in result['lines'] for value in ('private-owner-sentinel', 'private-root-sentinel', 'kernel-'))
    assert '1' in result['summary'] and '2' in result['summary']


def test_tasks_are_independent_copies_with_unknown_names():
    data = report(states=('failed',))
    data['tasks'][0]['extra'] = {'nested': ['原始字段']}
    before = deepcopy(data)
    result = present(data)
    assert result['tasks'][0]['app_id'] == 'kernel-task-0'
    assert result['tasks'][0]['status'] == '原始逐项原因 0'
    assert result['tasks'][0]['name'] == '未知任务'
    assert result['tasks'][0]['account_name'] == '未知账号'
    result['tasks'][0]['extra']['nested'].append('外部修改')
    assert data == before
    assert '未知任务' in result['lines'] and '未知账号' in result['lines']


@pytest.mark.parametrize(('state', 'retryable'), [
    ('failed', True), ('blocked', True), ('skipped', True), ('stopped', True),
    ('interrupted', True), ('running', False), ('succeeded', False),
    ('disabled', False), ('unknown', False),
])
def test_only_terminal_unsuccessful_tasks_are_retry_candidates(state, retryable):
    result = present(report('failed', (state,)))
    assert result['tasks'][0]['retryable'] is retryable
    assert result['tasks'][0]['state_label'] != state


@pytest.mark.parametrize(('started', 'finished', 'expected'), [
    ('2026-12-11T10:00:00+08:00', None, '尚未结束'),
    ('2026-12-11T10:00:00+08:00', '', '尚未结束'),
    ('bad-date', '2026-12-11T10:00:00+08:00', '未知'),
    ('2026-12-11T10:00:01+08:00', '2026-12-11T10:00:00+08:00', '未知'),
    ('2026-12-11T10:00:00', '2026-12-11T10:00:00+08:00', '未知'),
    ('2026-12-11T10:00:00+08:00', '2026-12-12T12:03:04+08:00', '1 天 2 小时 3 分 4 秒'),
    ('2026-12-11T10:00:00+08:00', '2026-12-11T10:00:00+08:00', '0 秒'),
])
def test_duration_handles_missing_bad_negative_and_long_times(started, finished, expected):
    data = report()
    data.update(started_at=started, finished_at=finished)
    assert present(data)['duration'] == expected


def test_empty_task_report_does_not_invent_completed_count():
    result = present(report())
    assert result['tasks'] == [] and result['counts'] == {}
    assert '没有逐项执行记录' in result['summary']
    assert '完成 0' not in result['lines']
@pytest.mark.parametrize('states', [('skipped', 'disabled'), ('blocked', 'skipped'), ('blocked', 'disabled')])
def test_mixed_unexecuted_tasks_are_not_called_partially_completed(states):
    from zzz_od.gui.services.execution_report_presenter import build_report_view
    report = {'app_id': 'one_dragon', 'instance_idx': 1, 'state': 'completed', 'tasks': [
        {'app_id': f'task{i}', 'instance_idx': 1, 'state': state} for i, state in enumerate(states)
    ]}
    assert build_report_view(report)['title'] == '本轮任务均未执行'
