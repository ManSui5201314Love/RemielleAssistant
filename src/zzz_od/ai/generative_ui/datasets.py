"""把已脱敏的工具结果转换成有来源、范围的有限展示数据集。"""
from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from zzz_od.ai.task_receipt import TASK_STATES
from zzz_od.ai.web_tools import validate_sources

_RUN_LABELS = {'completed': '已完成', 'partial': '部分完成', 'skipped': '跳过', 'failed': '失败',
               'stopped': '已停止', 'not_started': '未启动', 'interrupted': '中断', 'running': '运行中'}


def _number(value: Any) -> int | float | None:
    return value if type(value) in {int, float} and math.isfinite(value) and abs(value) <= 1_000_000_000 else None


def _metric(identity: str, label: str, value: Any, unit: str = '', maximum: Any = None) -> dict[str, Any]:
    metric: dict[str, Any] = {'id': identity, 'label': label, 'value': _number(value), 'unit': unit}
    bound = _number(maximum)
    if bound is not None and bound > 0:
        metric['maximum'] = bound
    return metric


class DataCatalog:
    """每轮独立，仅收录允许的业务字段，不包含凭据、文件和网络读取能力。"""

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._web_sources: dict[str, dict[str, Any]] = {}

    def record_web_sources(self, sources: list[dict[str, Any]]) -> None:
        """登记已验证的来源，不能用模型填写的标题伪造新来源。"""
        validate_sources(sources)
        self._web_sources = {source['id']: deepcopy(source) for source in sources}

    def resolve_web_source(self, identity: str) -> dict[str, Any]:
        source = self._web_sources.get(identity)
        if source is None:
            raise ValueError('此联网来源不在本轮真实查询结果中')
        return {'kind': 'web', 'label': source['title'][:160], 'ref': source['id'],
                'scope': '已返回的公开资料，由模型整理，需结合原文核实', 'updated_at': source['retrieved_at'][:80]}

    def record(self, name: str, result: dict[str, Any]) -> list[dict[str, Any]]:
        """失败结果不变成示例数据；只有程序能分配数据集编号。"""
        if result.get('ok') is not True or len(self._items) >= 40:
            return []
        datasets: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = []
        miyoushe = name.startswith('get_miyoushe_')
        source = {'kind': 'tool', 'label': '米游社接口快照' if miyoushe else '本地运行记录',
                  'scope': '当前账号本次查询返回范围',
                  'updated_at': str(result.get('observed_at', '未知'))[:80]}
        if name == 'get_miyoushe_notes':
            datasets.append(('游戏便笺', {'metrics': self._notes(result)}, None))
        elif name == 'get_miyoushe_dashboard':
            sections = result.get('sections', {})
            profile = sections.get('profile', {})
            if profile.get('ok') is True:
                data = profile.get('data', {})
                datasets.append(('账号概况', {'metrics': [_metric(key, label, data.get(key), unit) for key, label, unit in (
                    ('active_days', '活跃天数', '天'), ('agent_count', '代理人', '位'),
                    ('bangboo_count', '邦布', '只'), ('achievements', '成就', '项'))]}, None))
            notes = sections.get('notes', {})
            if notes.get('ok') is True:
                datasets.append(('游戏便笺', {'metrics': self._notes(notes.get('data', {}))}, None))
            for key, label in (('agents', '代理人等级'), ('bangboos', '邦布等级')):
                section = sections.get(key, {})
                if section.get('ok') is True and isinstance(section.get('data'), list) and section['data']:
                    rows = section['data'][:60]
                    chart = {'kind': 'hbar', 'labels': [str(row.get('name', '未知'))[:80] for row in rows],
                             'series': [{'name': '等级', 'values': [_number(row.get('level')) for row in rows]}],
                             'unit': '级', 'scope': f'本次查询返回的前 {len(rows)} 位；不代表全部角色'}
                    datasets.append((label, {'metrics': [_metric('count', '本次展示数量', len(rows), '位')]}, chart))
            gacha = sections.get('gacha', {})
            pools = gacha.get('data', {}).get('pools', {}) if gacha.get('ok') is True else {}
            good = [(str(pool.get('name', key))[:80], pool['data']) for key, pool in pools.items()
                    if pool.get('ok') is True and isinstance(pool.get('data'), dict)]
            if good:
                chart = {'kind': 'bar', 'labels': [label for label, _ in good],
                         'series': [{'name': '已同步次数', 'values': [_number(data.get('synced_count')) for _, data in good]},
                                    {'name': '已同步 S 级', 'values': [_number(data.get('s_count')) for _, data in good]}],
                         'unit': '次', 'scope': '仅本轮已同步记录；受官方接口和分页范围限制，不是账号全部历史或保底预测'}
                datasets.append(('调频同步摘要', {'metrics': [_metric('pools', '本轮成功同步频道', len(good), '个')]}, chart))
        elif name == 'get_account_state':
            energy = result.get('energy', {})
            datasets.append(('本地电量估算', {'metrics': [_metric('energy', '估算电量', energy.get('estimated'), '点', energy.get('maximum'))]}, None))
            source['scope'] = '本地记录加自然恢复估算，非实时游戏接口'
        elif name in {'get_execution_history', 'list_tasks', 'list_schedules'} and isinstance(result.get('items'), list):
            rows = result['items']
            metrics = [_metric('count', '本页返回', len(rows), '条'), _metric('total', '匹配记录', result.get('total'), '条')]
            chart = None
            if name == 'get_execution_history' and rows:
                states = TASK_STATES if result.get('kind') == 'tasks' else _RUN_LABELS
                chart = {'kind': 'bar', 'labels': list(states.values()),
                         'series': [{'name': '本页记录', 'values': [sum(row.get('outcome', row.get('state')) == state for row in rows) for state in states]}],
                         'unit': '条', 'scope': '仅当前查询返回的一页；不是全部历史成功率'}
            datasets.append(('本地查询摘要', {'metrics': metrics}, chart))
        descriptors: list[dict[str, Any]] = []
        for title, dashboard, chart in datasets:
            identity = f'data_{len(self._items) + 1}'
            bound_source = {**source, 'ref': identity}
            checklist = None
            if title == '游戏便笺':
                notes = result if name == 'get_miyoushe_notes' else result.get('sections', {}).get('notes', {}).get('data', {})
                checklist = self._note_checklist(notes)
            elif name in {'list_tasks', 'get_execution_history'}:
                items = []
                for index, row in enumerate(result.get('items', [])[:40]):
                    status = row.get('record_status') if name == 'list_tasks' else row.get('outcome', row.get('state'))
                    known = {0: '待运行', 1: '完成', 2: '失败', 3: '运行中'} if name == 'list_tasks' else (
                        TASK_STATES if result.get('kind') == 'tasks' else _RUN_LABELS)
                    valid_status = type(status) is (int if name == 'list_tasks' else str) and status in known
                    items.append({'id': f'item_{index}', 'label': str(row.get('name') or row.get('app_id') or row.get('id', '未知'))[:200],
                                  'group': known[status] if valid_status else '未知',
                                  'done': (status in {1, 'completed', 'succeeded'}) if valid_status else None})
                checklist = {'origin': 'program', 'items': items} if items else None
            self._items[identity] = {'dashboard': dashboard, 'chart': chart, 'checklist': checklist, 'source': bound_source}
            supports = [kind for kind in ('dashboard', 'chart', 'checklist') if self._items[identity][kind] is not None]
            descriptors.append({'id': identity, 'title': title, 'supports': supports,
                                'scope': chart['scope'] if chart else source['scope']})
        return descriptors

    @staticmethod
    def _notes(data: dict[str, Any]) -> list[dict[str, Any]]:
        energy = data.get('energy', {})
        activity = data.get('engagement', {})
        metrics = [_metric('energy', '电量', energy.get('current'), '点', energy.get('maximum')),
                   _metric('activity', '活跃度', activity.get('current'), '点', activity.get('maximum'))]
        for key, label in (('bounty_commission', '悬赏委托'), ('survey_points', '调查点数'), ('weekly_task', '每周任务')):
            if isinstance(data.get(key), dict):
                progress = data[key]
                metrics.append(_metric(key, label, progress.get('current'), '点', progress.get('maximum')))
        return metrics

    @staticmethod
    def _note_checklist(data: dict[str, Any]) -> dict[str, Any] | None:
        items: list[dict[str, Any]] = []
        if data.get('scratch_card') in {'done', 'pending'}:
            items.append({'id': 'scratch_card', 'label': '刮刮卡', 'done': data['scratch_card'] == 'done'})
        for key, label in (('engagement', '活跃度'), ('weekly_task', '每周任务'), ('survey_points', '调查点数')):
            progress = data.get(key, {})
            current, maximum = _number(progress.get('current')), _number(progress.get('maximum'))
            if current is not None and maximum is not None and maximum > 0:
                items.append({'id': key, 'label': f'{label} {current:g}/{maximum:g}', 'done': current >= maximum})
        return {'origin': 'game', 'items': items} if items else None

    def resolve(self, identity: str, kind: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """引用只在当前轮解析；不能跨账号读取任意缓存。"""
        item = self._items.get(identity)
        if item is None or kind not in {'chart', 'dashboard', 'checklist'} or item[kind] is None:
            raise ValueError('此数据集在本轮不可用或不支持该组件，请先查询对应资料')
        return deepcopy(item[kind]), deepcopy(item['source'])
