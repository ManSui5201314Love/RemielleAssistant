"""有界执行审计。独立于业务完成记录，不用于自动重放任务。"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import uuid
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


class ExecutionHistory:
    def __init__(self, path: Path, limit: int = 30) -> None:
        self.path: Path = path
        self.limit: int = max(1, limit)
        self.error: str = ''
        self._lock: RLock = RLock()
        self._runs: list[dict[str, Any]] = []
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('runs'), list):
                    raise ValueError('执行报告格式无效')
                self._runs = data['runs']
                self._validate(self._runs)
                changed = False
                for report in self._runs:
                    if report.get('state') == 'running':
                        self._close(report, 'interrupted', '上次进程未正常结束，未自动续跑')
                        changed = True
                self._runs = self._runs[-self.limit:]
                if changed:
                    self._save()
        except (OSError, ValueError, TypeError) as exc:
            self.error = f'执行报告无法读取，原文件已保留：{exc}'
            self._runs = []

    @staticmethod
    def _validate(runs: list[dict[str, Any]]) -> None:
        """落盘数据属于外部输入；字段错误不能等到报告页面才触发崩溃。"""
        report_ids: set[str] = set()
        run_states = {'running', 'completed', 'failed', 'stopped', 'not_started', 'interrupted'}
        task_states = {'running', 'succeeded', 'failed', 'blocked', 'disabled', 'skipped', 'stopped', 'interrupted'}

        def fields(entry: dict[str, Any], states: set[str], times: tuple[str, ...]) -> None:
            if not isinstance(entry, dict):
                raise ValueError('执行报告条目必须是对象')
            if not isinstance(entry.get('app_id'), str) or not entry['app_id']:
                raise ValueError('执行报告缺少任务编号')
            if not isinstance(entry.get('group_id'), str) or not isinstance(entry.get('status'), str):
                raise ValueError('执行报告的分组或状态说明无效')
            idx = entry.get('instance_idx')
            if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0:
                raise ValueError('执行报告账号编号无效')
            if not isinstance(entry.get('state'), str) or entry['state'] not in states:
                raise ValueError('执行报告状态无效')
            for key in times:
                value = entry.get(key)
                if not isinstance(value, str):
                    raise ValueError(f'执行报告缺少时间字段 {key}')
                datetime.fromisoformat(value)

        for report in runs:
            fields(report, run_states, ('started_at',))
            report_id = report.get('id')
            if not isinstance(report_id, str) or not report_id or report_id in report_ids:
                raise ValueError('执行报告编号缺失或重复')
            report_ids.add(report_id)
            if report['state'] == 'running':
                if report.get('finished_at') is not None:
                    raise ValueError('运行中的报告不能有结束时间')
            else:
                fields(report, run_states, ('finished_at',))
            if not isinstance(report.get('tasks'), list):
                raise ValueError('执行报告缺少任务列表')
            task_keys: set[tuple[str, int, str]] = set()
            for task in report['tasks']:
                fields(task, task_states, ('started_at', 'updated_at'))
                key = (task['app_id'], task['instance_idx'], task['group_id'])
                if key in task_keys or (task['state'] == 'running' and report['state'] != 'running'):
                    raise ValueError('任务报告重复或终态不一致')
                task_keys.add(key)

    def _save(self) -> None:
        if self.error:
            raise ValueError(self.error)
        name: str | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, name = tempfile.mkstemp(prefix='.runs-', suffix='.tmp', dir=self.path.parent)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                json.dump({'schema': 1, 'runs': self._runs}, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        except OSError as exc:
            self.error = f'执行报告无法写入，原文件已保留：{exc}'
            raise
        finally:
            if name is not None:
                with suppress(OSError):
                    Path(name).unlink(missing_ok=True)

    def begin(self, app_id: str, instance_idx: int, group_id: str) -> str:
        with self._lock:
            if self.error:
                raise ValueError(self.error)
            report_id = uuid.uuid4().hex
            self._runs.append({
                'id': report_id, 'app_id': app_id, 'instance_idx': instance_idx, 'group_id': group_id,
                'state': 'running', 'status': '', 'started_at': _now(), 'finished_at': None, 'tasks': [],
            })
            self._runs = self._runs[-self.limit:]
            self._save()
            return report_id

    def task(self, report_id: str, app_id: str, instance_idx: int, group_id: str, state: str, status: str) -> None:
        with self._lock:
            report = next(item for item in self._runs if item['id'] == report_id)
            key = (app_id, instance_idx, group_id)
            entry = next((item for item in report['tasks'] if (item['app_id'], item['instance_idx'], item['group_id']) == key), None)
            if entry is None:
                entry = {'app_id': app_id, 'instance_idx': instance_idx, 'group_id': group_id, 'started_at': _now()}
                report['tasks'].append(entry)
            entry.update(state=state, status=status, updated_at=_now())
            self._save()

    @staticmethod
    def _close(report: dict[str, Any], state: str, status: str) -> None:
        report.update(state=state, status=status, finished_at=_now())
        for task in report['tasks']:
            if task.get('state') == 'running':
                task.update(state=state if state in {'stopped', 'interrupted'} else 'failed', status=status, updated_at=_now())

    def finish(self, report_id: str, state: str, status: str) -> None:
        with self._lock:
            report = next(item for item in self._runs if item['id'] == report_id)
            self._close(report, state, status)
            self._save()

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(list(reversed(self._runs)))
