"""有明确请求预算的真实模型验收，默认不联网、不输出凭据或内部推理。"""
from __future__ import annotations

import argparse
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from typing import Any

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

import requests
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from zzz_od.ai.provider import DeepSeekProvider, ProviderError, Reply
from zzz_od.ai.storage import SecretStore
from zzz_od.ai.web_tools import WebTools
from zzz_od.gui.services.chat_controller import ChatController
from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface
from zzz_od.miyoushe.service import MiyousheService
from zzz_od.miyoushe.store import MiyousheStore

ROOT = Path(__file__).resolve().parents[1]
MAX_REQUESTS = 24
MAX_OUTPUT = 8192
CASES = [
    ('flash-tabs', 'v4', 'none', '不要查询账号。请用能点击切换的色块讲解击破、支援和输出三个队伍分工，最后接两句结论。', {'tabs'}),
    ('flash-calculator', 'v4', 'low', '我假设现在电量180，目标240，每点恢复6分钟。做一个能自己拖动或输入数字的本地计算器，再说明公式与假设。不查询账号。', {'calculator'}),
    ('flash-chart', 'v4', 'high', '我提供的四日示例资源获取是40、80、未知、120，使用是20、40、60、80。用两组折线画出来，单位个，来源写用户提供的示例，未知不要当0。不查询账号。', {'chart'}),
    ('flash-composition', 'v4', 'max', '不用查询账号。先对比“先做日常”和“先培养角色”两个方案的优缺点，耗时未知；接着给我一张可勾选的个人准备清单，两者之间要有解释文字。', {'comparison', 'checklist'}),
    ('pro-form', 'v4-pro', 'none', '我想安排今晚，但目标和可用时间还没定。请先给我一张可以明确提交的交互表单，让我选择目标并填写分钟数，不要代选、不创建计划、不启动任务。', {'form'}),
    ('pro-flow', 'v4-pro', 'low', '用能点选节点的流程图说明：检查配置，配置齐全就准备运行，缺配置就前往设置或跳过。画出条件分支，只讲解，不执行。', {'flowchart'}),
    ('pro-timeline', 'v4-pro', 'high', '不用查询账号。给我一张可点击的个人时间轴：20点确认目标，20点10分整理计划。都只是未执行的个人规划，不创建定时任务。', {'timeline'}),
    ('pro-dashboard', 'v4-pro', 'max', '做一张明确标记为虚构演示数据的看板：电量180/240，活跃度200/400，代理人数量未知；单位和来源写清楚。不查询账号，不用此示例推断真实状态。', {'dashboard'}),
]


class Budget:
    """限制真实 HTTP 模型请求，不自动重试，也不保存完整请求。"""

    def __init__(self) -> None:
        self.requests: int = 0
        self.output_allowance: int = 0
        self.web_calls: int = 0
        self.account_calls: int = 0

    def post(self, url: str, **kwargs: Any) -> Any:
        if self.requests >= MAX_REQUESTS:
            raise ProviderError('真实验收已达到 24 次模型请求上限')
        body = dict(kwargs['json'])
        body['max_tokens'] = min(body['max_tokens'], MAX_OUTPUT)
        kwargs['json'] = body
        self.requests += 1
        self.output_allowance += body['max_tokens']
        return requests.post(url, **kwargs)


class BoundedProvider:
    """测试仅开放本例需要的工具，意外写工具在进入 Agent 前即被拒绝。"""

    def __init__(self, provider: DeepSeekProvider, allowed: set[str]) -> None:
        self.provider: DeepSeekProvider = provider
        self.allowed: set[str] = allowed

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                 cancel: Event, delta: Callable[[str], None]) -> Reply:
        reply = self.provider.complete(messages, [tool for tool in tools if tool['function']['name'] in self.allowed], cancel, delta)
        if any(call.name not in self.allowed for call in reply.tools):
            raise ProviderError('验收模型请求了本例未开放的工具，本轮没有执行该工具')
        return reply


def answers(component: dict[str, Any]) -> dict[str, Any]:
    """隔离测试明确提交的答案，不作为产品的自动预选逻辑。"""
    result: dict[str, Any] = {}
    for field in component['props']['fields']:
        kind = field['type']
        if kind in {'single', 'select', 'multi'}:
            selected = field['options'][0]['id']
            value: Any = [selected] if kind == 'multi' else selected
        elif kind in {'number', 'slider'}:
            value = min(field['maximum'], max(field['minimum'], 30))
        elif kind == 'date':
            value = '2026-12-06'
        elif kind == 'time':
            value = '20:00'
        else:
            value = '测试选择：先讨论每日安排，不授权执行'
        result[field['id']] = value
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-live', action='store_true', help='明确启用有预算的计费模型验收')
    parser.add_argument('--with-account', action='store_true', help='增加一次真实米游社便笺看板验收')
    parser.add_argument('--with-web', action='store_true', help='增加一次公开公告检索与交互展示验收')
    parser.add_argument('--case-prefix', default='', help='只运行名称前缀匹配的用例')
    args = parser.parse_args()
    if not args.run_live:
        parser.print_help()
        return 0
    key = SecretStore(ROOT / 'config/ai/deepseek.bin').read()
    if not key:
        print('未配置 DeepSeek 密钥，未运行真实测试。')
        return 2
    app = QApplication.instance() or QApplication([])
    budget = Budget()
    records: list[dict[str, Any]] = []
    cases = list(CASES)
    if args.with_account:
        cases.append(('account-dashboard', 'v4', 'low', '只查询当前米游社便笺，用实际返回的 ui_datasets 引用做一张电量和活跃度看板，注明快照时间与未知项。不要编造余额，不执行任何操作。', {'dashboard'}))
    if args.with_web:
        cases.append(('web-tabs', 'v4', 'none', '请搜索绝区零官方网站，给我一条公开公告来源，并用可切换的两个色块说明“这条资料说了什么”和“还有什么需要核实”。组件引用本轮真实web来源编号。不要查询游戏账号。', {'tabs'}))
    destination = ROOT / 'work/generative-ui-live.json'
    with TemporaryDirectory(prefix='remielle-live-ui-', dir=ROOT / 'work') as directory:
        root = Path(directory).resolve()
        assert root.is_relative_to((ROOT / 'work').resolve())
        controller = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=root)
        controller.secrets.read = lambda: key
        if args.with_account:
            private = ROOT / 'config/miyoushe/01.bin'
            if private.is_file():
                target = root / 'miyoushe/01.bin'
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(private.read_bytes())
            service = MiyousheService(MiyousheStore(root / 'miyoushe'))
            query = service.query
            def bounded_query(account: int, name: str, arguments: dict[str, Any], cancel: Event) -> dict[str, Any]:
                if budget.account_calls >= 2:
                    return {'ok': False, 'error': '只读账号验收达到查询上限'}
                budget.account_calls += 1
                return query(account, name, arguments, cancel)
            service.query = bounded_query
            controller._miyoushe_service = service
            controller.miyoushe.service = service
        def web_factory(secret: str) -> WebTools:
            web = WebTools(secret)
            execute = web.execute
            def bounded_web(name: str, arguments: dict[str, Any], cancel: Event) -> dict[str, Any]:
                if budget.web_calls >= 2:
                    return {'ok': False, 'error': '公开资料验收达到查询上限'}
                budget.web_calls += 1
                return execute(name, arguments, cancel)
            web.execute = bounded_web
            return web
        controller._web_factory = web_factory
        page = RemielleChatInterface(controller)
        page.resize(1100, 900)
        page.show()
        try:
            for name, model, intensity, prompt, expected in cases:
                if not name.startswith(args.case_prefix):
                    continue
                if budget.requests >= MAX_REQUESTS:
                    break
                started = time.monotonic()
                before = budget.requests
                allowed = {'render_ui'}
                if name == 'account-dashboard':
                    allowed.add('get_miyoushe_notes')
                if name == 'web-tabs':
                    allowed.update({'web_search', 'read_web_page'})
                controller._provider_factory = lambda secret, selected, effort, tools=allowed: BoundedProvider(
                    DeepSeekProvider(secret, selected, effort, post=budget.post), tools)
                controller.config.save(model, intensity, web_search=name == 'web-tabs', auto_approve=False)
                controller.new_conversation()
                chunks: list[int] = []
                def count_delta(text: str, buffer: list[int] = chunks) -> None:
                    buffer.append(len(text))
                controller.delta.connect(count_delta)
                sent = controller.send(prompt)
                handled: set[str] = set()
                deadline = time.monotonic() + 180
                while controller.busy and time.monotonic() < deadline:
                    app.processEvents()
                    pending = controller.pending_ui_form
                    if pending and pending['id'] not in handled:
                        component = next(item for item in controller.ui_document['components'] if item['component_id'] == pending['component_id'])
                        assert controller.ui_document['states'][pending['component_id']]['values'] == {}
                        handled.add(pending['id'])
                        controller.submit_ui_form(pending['id'], answers(component))
                    QTest.qWait(5)
                if controller.busy:
                    controller.cancel()
                    stop = time.monotonic() + 25
                    while controller.busy and time.monotonic() < stop:
                        app.processEvents()
                        QTest.qWait(5)
                controller.delta.disconnect(count_delta)
                last = next((message for message in reversed(controller.messages) if message['role'] == 'assistant'), {})
                document = last.get('ui', {})
                actual = {item['type'] for item in document.get('components', [])}
                native = page.transcript.items[-1].ui_content.cards if page.transcript.items else {}
                local_before = budget.requests
                tabs = next((card for card in native.values() if card.data['type'] == 'tabs'), None)
                if tabs and len(tabs.buttons) > 1:
                    tabs.buttons[1].click()
                    app.processEvents()
                record = {'case': name, 'model': model, 'intensity': intensity, 'sent': sent,
                          'ok': sent and not controller.busy and not controller.status_is_error and expected <= actual and len(native) == len(document.get('components', [])),
                          'components': sorted(actual), 'native_components': len(native), 'model_requests': budget.requests - before,
                          'local_interaction_requests': budget.requests - local_before, 'stream_chunks': len(chunks),
                          'tools': [{key: step[key] for key in ('name', 'state')} for step in last.get('tool_steps', [])],
                          'error': controller.status_text if controller.status_is_error else '',
                          'elapsed_seconds': round(time.monotonic() - started, 2)}
                records.append(record)
                result = {'budget': {'maximum_requests': MAX_REQUESTS, 'maximum_output_per_request': MAX_OUTPUT,
                                     'model_requests': budget.requests, 'output_token_allowance': budget.output_allowance,
                                     'web_calls': budget.web_calls, 'account_calls': budget.account_calls}, 'cases': records}
                destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps(record, ensure_ascii=False), flush=True)
                if controller.busy or any(word in record['error'] for word in ('密钥', '余额')):
                    break
        finally:
            page.close()
            page.deleteLater()
            controller.shutdown()
            app.processEvents()
            key = ''
    print(f'已记录 {len(records)} 项；模型请求 {budget.requests}/{MAX_REQUESTS}。报告不包含密钥或内部推理。', flush=True)
    return 0 if records and all(record['ok'] for record in records) else 1


if __name__ == '__main__':
    raise SystemExit(main())
