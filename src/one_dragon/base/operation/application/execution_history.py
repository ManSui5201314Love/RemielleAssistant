"""有界执行审计。独立于业务完成记录，不用于自动重放任务。"""
from __future__ import annotations

import copy
import json
import math
import os
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any

import psutil

from one_dragon.utils.file_lock import file_lock


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


class ExecutionHistory:
    def __init__(self, path: Path, limit: int = 30) -> None:
        """加载共享报告，保留损坏原件，不接管其他存活进程的任务。"""
        self.path: Path = path
        self.limit: int = max(1, limit)
        self.error: str = ''
        self._lock: RLock = RLock()
        self._runs: list[dict[str, Any]] = []
        self._pending: dict[str, dict[str, Any]] = {}
        self._owner: dict[str, Any] = {
            'pid': os.getpid(), 'created_at': psutil.Process().create_time(), 'writer': uuid.uuid4().hex,
        }
        self.reload()

    def _refresh(self) -> None:
        """在文件锁内读取最新版本，并合并本写入者尚未落盘的结果。"""
        runs = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('runs'), list):
                raise ValueError('执行报告格式无效')
            runs = data['runs']
            self._validate(runs)
        merged = {report['id']: report for report in runs}
        merged.update(copy.deepcopy(self._pending))
        self._runs = list(merged.values())
        for report in self._runs:
            if report['state'] == 'running' and not self._owner_running(report.get('owner')):
                self._close(report, 'interrupted', '上次进程未正常结束，未自动续跑')
                self._remember(report)

    def _owner_running(self, owner: dict[str, Any] | None) -> bool:
        """用 PID 和创建时间共同识别进程，访问受限时保守按存活处理。"""
        if owner is None:
            return False
        if owner['pid'] == self._owner['pid'] and owner['created_at'] == self._owner['created_at']:
            return True
        try:
            process = psutil.Process(owner['pid'])
            return process.create_time() == owner['created_at'] and process.status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False
        except psutil.AccessDenied:
            return True

    def _remember(self, report: dict[str, Any]) -> None:
        """仅合并有明确改动的报告，避免用整个缓存覆盖其他写入者。"""
        for index, existing in enumerate(self._runs):
            if existing['id'] == report['id']:
                self._runs[index] = report
                break
        else:
            self._runs.append(report)
        self._pending[report['id']] = copy.deepcopy(report)

    def _trim(self) -> None:
        """优先保留活动报告，终态按数量上限清理，避免丢失仍运行的审计。"""
        active = {report['id'] for report in self._runs if report['state'] == 'running'}
        closed = [report['id'] for report in self._runs if report['state'] != 'running']
        remaining = max(0, self.limit - len(active))
        retained = active | set(closed[-remaining:] if remaining else [])
        self._runs = [report for report in self._runs if report['id'] in retained]
        self._pending = {key: report for key, report in self._pending.items() if key in retained}

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """串行化跨线程、跨进程的完整读改写，I/O 失败允许下一次重试。"""
        with self._lock:
            try:
                with file_lock(self.path.with_name(self.path.name + '.lock')):
                    self._refresh()
                    yield
                    self._trim()
                    if self._pending:
                        self._save()
                self.error = ''
            except (OSError, ValueError, TypeError) as exc:
                self.error = f'执行报告暂时无法读取或写入，原文件已保留：{exc}'
                raise

    def reload(self) -> bool:
        """重读修复后的文件或重试未保存结果；失败保留原件和内存结果。"""
        try:
            with self._transaction():
                return True
        except (OSError, ValueError, TypeError):
            return False

    @staticmethod
    def _validate(runs: list[dict[str, Any]]) -> None:
        """落盘数据属于外部输入；字段错误不能等到报告页面才触发崩溃。"""
        report_ids: set[str] = set()
        run_states = {'running', 'completed', 'failed', 'stopped', 'not_started', 'interrupted'}
        task_states = {'running', 'succeeded', 'failed', 'blocked', 'disabled', 'skipped', 'stopped', 'interrupted'}

        def fields(entry: dict[str, Any], states: set[str], times: tuple[str, ...]) -> None:
            """校验报告与任务共用的状态、账号和时间字段。"""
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
            owner = report.get('owner')
            if owner is not None and (
                not isinstance(owner, dict) or type(owner.get('pid')) is not int or owner['pid'] <= 0
                or type(owner.get('created_at')) not in {int, float}
                or not math.isfinite(owner['created_at']) or owner['created_at'] <= 0
                or not isinstance(owner.get('writer'), str) or not owner['writer']
            ):
                raise ValueError('执行报告的进程身份无效')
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
        """在共享文件锁内原子保存；只有替换成功才清除待保存结果。"""
        name: str | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, name = tempfile.mkstemp(prefix='.runs-', suffix='.tmp', dir=self.path.parent)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                json.dump({'schema': 1, 'runs': self._runs}, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
            self._pending.clear()
        finally:
            if name is not None:
                with suppress(OSError):
                    Path(name).unlink(missing_ok=True)

    def begin(self, app_id: str, instance_idx: int, group_id: str) -> str:
        """创建本写入者的报告，保存失败不伪造持续运行的审计。"""
        report = {
            'id': uuid.uuid4().hex, 'app_id': app_id, 'instance_idx': instance_idx, 'group_id': group_id,
            'state': 'running', 'status': '', 'started_at': _now(), 'finished_at': None, 'tasks': [],
            'owner': self._owner.copy(),
        }
        self._validate([report])
        try:
            with self._transaction():
                self._remember(report)
        except OSError:
            with self._lock:
                if report['id'] in self._pending:
                    self._close(report, 'interrupted', '执行报告创建失败，未能连续记录本轮运行')
                    self._remember(report)
            raise
        return report['id']

    def _owned_report(self, report_id: str) -> dict[str, Any]:
        """只允许创建报告的写入者提交结果，返回副本保护校验失败前的状态。"""
        report = next(item for item in self._runs if item['id'] == report_id)
        if report.get('owner') != self._owner:
            raise ValueError('不能修改其他写入者的执行报告')
        return copy.deepcopy(report)

    def task(self, report_id: str, app_id: str, instance_idx: int, group_id: str, state: str, status: str,
             temporary_config: bool = False) -> None:
        """更新本轮任务结果，暂时写入失败时保留待保存副本。"""
        with self._lock:
            report = self._owned_report(report_id)
            key = (app_id, instance_idx, group_id)
            entry = next((item for item in report['tasks'] if (item['app_id'], item['instance_idx'], item['group_id']) == key), None)
            if entry is None:
                entry = {'app_id': app_id, 'instance_idx': instance_idx, 'group_id': group_id, 'started_at': _now()}
                report['tasks'].append(entry)
            if temporary_config:
                entry['temporary_config'] = True
            entry.update(state=state, status=status, updated_at=_now())
            self._validate([report])
            self._remember(report)
            # 先接收本写入者的真实结果，拿锁或读取失败也能在恢复后重试。
            with self._transaction():
                return

    @staticmethod
    def _close(report: dict[str, Any], state: str, status: str) -> None:
        """关闭报告并收口仍在运行的子任务，不自动重放。"""
        report.update(state=state, status=status, finished_at=_now())
        for task in report['tasks']:
            if task.get('state') == 'running':
                task.update(state=state if state in {'stopped', 'interrupted'} else 'failed', status=status, updated_at=_now())

    def finish(self, report_id: str, state: str, status: str) -> None:
        """保存最终结果，继续复用此前未保存的逐项结果。"""
        with self._lock:
            report = self._owned_report(report_id)
            self._close(report, state, status)
            self._validate([report])
            self._remember(report)
            with self._transaction():
                return

    def cached_snapshot(self) -> list[dict[str, Any]]:
        """只复制内存中的最近结果，不刷新磁盘或重试待保存内容。"""
        with self._lock:
            return copy.deepcopy(list(reversed(self._runs)))

    def snapshot(self) -> list[dict[str, Any]]:
        """刷新共享报告并返回独立副本，失败时仍可查看最后已知结果。"""
        with self._lock:
            self.reload()
            return copy.deepcopy(list(reversed(self._runs)))
