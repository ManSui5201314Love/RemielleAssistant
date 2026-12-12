"""全局定时任务配置，保存失败时保留原文件和内存状态。"""

from __future__ import annotations

import os
import re
import tempfile
from copy import deepcopy
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from one_dragon.base.config.yaml_config import YamlConfig
from one_dragon.base.config.yaml_operator import invalidate_cache
from one_dragon.utils import os_utils, yaml_utils


@dataclass(slots=True)
class ScheduleTask:
    """一个按电脑本地时间执行的计划，实例与应用由现有运行系统解析。"""

    id: str
    name: str
    instance_idx: int
    app_id: str
    enabled: bool = True
    repeat: str = 'daily'
    time: str = '04:00'
    weekdays: list[int] = field(default_factory=lambda: list(range(1, 8)))
    date: str | None = None
    group_id: str = 'one_dragon'
    busy_policy: str = 'queue'
    last_trigger_at: str = ''
    last_status: str = ''
    last_message: str = ''

    def __post_init__(self) -> None:
        """拒绝无效计划，避免错误配置自动启动其他实例或任务。"""
        for key in ('id', 'name', 'app_id', 'group_id'):
            value = getattr(self, key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f'定时任务 {key} 不能为空')
        if type(self.instance_idx) is not int or self.instance_idx < 0:
            raise ValueError('定时任务实例编号必须是非负整数')
        if type(self.enabled) is not bool:
            raise ValueError('定时任务 enabled 必须是布尔值')
        if self.repeat not in ('daily', 'weekly', 'once'):
            raise ValueError('定时任务重复方式必须是 daily、weekly 或 once')
        if not isinstance(self.time, str) or re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', self.time) is None:
            raise ValueError('定时任务时间必须是有效的 HH:mm')
        if not isinstance(self.weekdays, list) or any(type(day) is not int or not 1 <= day <= 7 for day in self.weekdays):
            raise ValueError('定时任务星期必须是 1 到 7 的整数列表')
        self.weekdays = sorted(set(self.weekdays))
        if self.repeat == 'weekly' and not self.weekdays:
            raise ValueError('每周任务至少需要选择一个星期')
        if self.date is not None:
            try:
                if not isinstance(self.date, str) or date.fromisoformat(self.date).isoformat() != self.date:
                    raise ValueError('日期格式无效')
            except (ValueError, TypeError) as error:
                raise ValueError('定时任务日期必须是有效的 YYYY-MM-DD') from error
        if self.repeat == 'once' and self.date is None:
            raise ValueError('一次性任务必须指定日期')
        if self.busy_policy not in ('queue', 'skip'):
            raise ValueError('忙碌策略必须是 queue 或 skip')
        for key in ('last_trigger_at', 'last_status', 'last_message'):
            if not isinstance(getattr(self, key), str):
                raise ValueError(f'定时任务 {key} 必须是字符串')
        if self.last_trigger_at:
            try:
                datetime.fromisoformat(self.last_trigger_at)
            except ValueError as error:
                raise ValueError('最近触发时间格式无效') from error

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> ScheduleTask:
        """读取计划并拒绝未知字段，保留不兼容文件供用户检查。"""
        if not isinstance(value, dict):
            raise ValueError('定时任务条目必须是字典')
        unknown = set(value) - {item.name for item in fields(cls)}
        if unknown:
            raise ValueError(f'定时任务包含未知字段：{sorted(unknown)}')
        try:
            return cls(**value)
        except TypeError as error:
            raise ValueError(f'定时任务缺少必要字段：{error}') from error


class ScheduleConfig(YamlConfig):
    """全局计划列表；损坏配置只读，所有修改以原子替换落盘。"""

    def __init__(self, path: str | Path | None = None) -> None:
        """初始化配置；path 用于测试或显式选择配置文件。"""
        # 基类的宽松读取会吞掉解析错误，这里使用严格读取保护计划数据。
        super().__init__(module_name='schedule', is_mock=True)
        self.is_mock = False
        self.file_path = str(Path(path) if path is not None else Path(os_utils.get_path_under_work_dir('config')) / 'schedule.yml')
        self._write_file_path = self.file_path
        self.load_error: str | None = None
        self._tasks: list[ScheduleTask] = []
        self._revisions: dict[str, int] = {}
        self._change_count: int = 0
        self.data = {'version': 1, 'tasks': []}
        source = Path(self.file_path)
        if not source.exists():
            return
        try:
            data = yaml_utils.safe_load(source.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or data.get('version', 1) != 1 or not isinstance(data.get('tasks'), list):
                raise ValueError('定时配置必须包含 version: 1 和 tasks 列表')
            loaded = [ScheduleTask.from_dict(item) for item in data['tasks']]
            self._validate_unique(loaded)
            self.data = data
            self._tasks = loaded
        except (OSError, UnicodeError, ValueError, yaml.YAMLError) as error:
            self.load_error = f'无法读取定时任务配置 {source}：{error}'

    @staticmethod
    def _validate_unique(tasks: list[ScheduleTask]) -> None:
        """禁止重复编号，以确保触发记录属于唯一计划。"""
        if len({task.id for task in tasks}) != len(tasks):
            raise ValueError('定时任务编号重复')

    @property
    def tasks(self) -> list[ScheduleTask]:
        """返回副本，禁止调用方绕过持久化直接修改配置。"""
        return deepcopy(self._tasks)

    def get_task(self, task_id: str) -> ScheduleTask | None:
        """获取计划副本；删除后的计划返回空值。"""
        return next((deepcopy(task) for task in self._tasks if task.id == task_id), None)

    @property
    def change_count(self) -> int:
        """编辑或运行状态成功落盘后才变化，供界面快速判断是否需要刷新。"""
        return self._change_count

    def revision(self, task_id: str) -> int:
        """返回用户编辑次数，运行状态更新不会影响此值。"""
        return self._revisions.get(task_id, 0)

    def save(self) -> None:
        """写入同目录临时文件并替换；写入失败向调用方报告。"""
        if self.load_error:
            raise ValueError(self.load_error)
        target = Path(self.file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, prefix=f'.{target.name}.', suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                yaml.safe_dump(self.data, stream, allow_unicode=True, sort_keys=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            invalidate_cache(str(target))
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _commit(self, tasks: list[ScheduleTask], edited_ids: set[str]) -> None:
        """先保存再发布新状态，写入失败时内存也保持原样。"""
        if self.load_error:
            raise ValueError(self.load_error)
        validated = [ScheduleTask.from_dict(asdict(task)) for task in tasks]
        self._validate_unique(validated)
        previous = self.data
        self.data = {**previous, 'version': 1, 'tasks': [asdict(task) for task in validated]}
        try:
            self.save()
        except Exception:
            self.data = previous
            raise
        self._tasks = validated
        self._change_count += 1
        for task_id in edited_ids:
            self._revisions[task_id] = self.revision(task_id) + 1

    def save_tasks(self, tasks: list[ScheduleTask]) -> None:
        """整体保存计划，视为用户编辑，取消旧的等待请求。"""
        self._commit(tasks, {task.id for task in self._tasks} | {task.id for task in tasks})

    def upsert(self, task: ScheduleTask) -> None:
        """按编号新增或原位修改计划。"""
        tasks = self.tasks
        index = next((i for i, item in enumerate(tasks) if item.id == task.id), len(tasks))
        if index == len(tasks):
            tasks.append(task)
        else:
            tasks[index] = task
        self._commit(tasks, {task.id})

    def remove(self, task_id: str) -> None:
        """删除计划，不影响其他计划的时间和顺序。"""
        self._commit([task for task in self.tasks if task.id != task_id], {task_id})

    def set_enabled(self, task_id: str, enabled: bool) -> None:
        """启停计划并通知调度器取消此前的等待请求。"""
        task = self.get_task(task_id)
        if task is None:
            raise ValueError('定时任务不存在')
        self.upsert(replace(task, enabled=enabled))

    def update_runtime(self, task_id: str, *, last_status: str, last_message: str, last_trigger_at: str | None = None, enabled: bool | None = None) -> None:
        """持久化执行状态，不将一次性任务的自动禁用误判为用户编辑。"""
        tasks = self.tasks
        for task in tasks:
            if task.id != task_id:
                continue
            task.last_status = last_status
            task.last_message = last_message
            if last_trigger_at is not None:
                task.last_trigger_at = last_trigger_at
            if enabled is not None:
                task.enabled = enabled
            self._commit(tasks, set())
            return
