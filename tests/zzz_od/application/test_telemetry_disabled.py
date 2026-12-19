"""兼容调用也不能重新连接原作者的遥测服务。"""
from unittest.mock import Mock

import requests

from zzz_od.telemetry.aliyun_web_tracking import AliyunWebTrackingClient
from zzz_od.telemetry.telemetry_manager import TelemetryManager


def test_telemetry_never_collects_context_or_sends_requests(monkeypatch):
    request = Mock(side_effect=AssertionError('禁止遥测请求'))
    monkeypatch.setattr(requests.sessions.Session, 'request', request)
    ctx = Mock()
    telemetry = TelemetryManager(ctx)
    assert telemetry.initialize() is False
    assert telemetry.is_enabled() is False
    telemetry._send_event('app_launched', {'machine_id': '旧插件'})
    telemetry.shutdown()
    assert not ctx.mock_calls
    request.assert_not_called()


def test_legacy_tracking_client_is_inert_even_with_explicit_endpoint(monkeypatch):
    request = Mock(side_effect=AssertionError('禁止遥测请求'))
    monkeypatch.setattr(requests.sessions.Session, 'request', request)
    client = AliyunWebTrackingClient('https://telemetry.invalid/track')
    client.send('app_launched', {'user_id': '旧调用'})
    request.assert_not_called()
