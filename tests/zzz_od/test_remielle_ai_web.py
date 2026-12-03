"""联网仅使用官方固定接口，参数、响应与取消均在执行边界验证。"""
import json
from threading import Event
from unittest.mock import Mock

import pytest
import requests

from zzz_od.ai.provider import Cancelled


class Response:
    def __init__(self, data, status=200):
        self.data = data
        self.status_code = status
        self.closed = False

    def iter_content(self, chunk_size):
        yield json.dumps(self.data).encode()

    def close(self):
        self.closed = True


def web(post):
    from zzz_od.ai.web_tools import WebTools
    return WebTools('offline-private-key', post=post)


def test_search_has_bounded_results_sources_and_uses_same_key_without_leaking_it():
    post = Mock(return_value=Response({'results': [
        {'title': '官方公告', 'url': 'https://example.com/news', 'summary': '新内容', 'date': '2026-12-04'},
        {'title': '本机地址', 'url': 'http://127.0.0.1/private', 'summary': '不可打开'},
    ]}))
    client = web(post)
    result = client.execute('web_search', {'query': '绝区零 更新', 'count': 3}, Event())
    assert result['ok'] and len(result['results']) == 1
    assert result['results'][0]['source_id'] == 'web1'
    assert client.sources[0]['url'] == 'https://example.com/news'
    assert result['results'][0]['summary'] == '新内容'
    assert post.call_args.args == ('https://api.deepseek.com/v1/tools/search',)
    assert post.call_args.kwargs['json'] == {'query': '绝区零 更新', 'count': 3, 'need_content': False}
    assert post.call_args.kwargs['allow_redirects'] is False
    assert 'offline-private-key' not in json.dumps(result) + repr(client)
    assert client.execute('web_search', {'count': 3, 'query': '绝区零 更新'}, Event()) == result
    assert post.call_count == 1


def test_web_page_can_be_read_in_pages_without_fetching_again():
    post = Mock(return_value=Response({'title': '公告', 'content': '\n'.join(f'正文{i}' for i in range(8))}))
    client = web(post)
    first = client.execute('read_web_page', {'url': 'https://example.com/news', 'start_line': 0, 'line_count': 3}, Event())
    assert first['ok'] and first['next_line'] == 3 and '0: 正文0' in first['content']
    second = client.execute('read_web_page', {'url': 'https://example.com/news', 'start_line': 3, 'line_count': 3}, Event())
    assert '3: 正文3' in second['content'] and second['source_id'] == first['source_id']
    assert post.call_count == 1 and post.return_value.closed


@pytest.mark.parametrize('name,args', [
    ('web_search', {'query': 'x', 'count': True}), ('web_search', {'query': 'x', 'count': 100}),
    ('web_search', {'query': 'x', 'cookie': 'private'}), ('web_search', {'query': 'x' * 129}),
    ('read_web_page', {'url': 'file:///C:/private'}), ('read_web_page', {'url': 'http://localhost/a'}),
    ('read_web_page', {'url': 'http://192.168.1.1/a'}), ('read_web_page', {'url': 'https://user:pass@example.com'}),
    ('read_web_page', {'url': 'https://example.com/\nsecret'}),
])
def test_bad_web_arguments_do_not_send_requests(name, args):
    post = Mock()
    result = web(post).execute(name, args, Event())
    assert result['ok'] is False
    post.assert_not_called()


@pytest.mark.parametrize('response', [Response({'unexpected': []}), Response({'error': {'message': 'offline-private-key'}}),
                                      Response({'results': 'bad'}), Response({}, 429), Response({}, 401)])
def test_bad_network_responses_are_errors_and_never_expose_raw_body(response):
    result = web(Mock(return_value=response)).execute('web_search', {'query': '公告'}, Event())
    assert result['ok'] is False and 'offline-private-key' not in str(result)
    assert response.closed


def test_cancelled_and_oversized_response_are_not_consumed_as_success():
    post = Mock(side_effect=requests.Timeout('offline-private-key'))
    assert not web(post).execute('web_search', {'query': '公告'}, Event())['ok']
    cancel = Event()
    cancel.set()
    with pytest.raises(Cancelled):
        web(post).execute('web_search', {'query': '公告'}, cancel)
    assert post.call_count == 1
    oversized = Response({'results': [{'content': 'x' * 2_100_000}]})
    assert not web(Mock(return_value=oversized)).execute('web_search', {'query': '公告'}, Event())['ok']
    assert oversized.closed


def test_cancel_during_response_closes_it_without_publishing_partial_sources():
    cancel = Event()
    class Interrupted(Response):
        def iter_content(self, chunk_size):
            yield b'{"results":['
            cancel.set()
            yield b']}'
    response = Interrupted({})
    client = web(Mock(return_value=response))
    with pytest.raises(Cancelled):
        client.execute('web_search', {'query': '公告'}, cancel)
    assert response.closed and not client.sources
