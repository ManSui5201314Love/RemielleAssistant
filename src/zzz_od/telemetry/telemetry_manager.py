"""已禁用的兼容接口。产品不采集机器标识、会话或使用数据。"""
from typing import Any


class TelemetryManager:
    """保留旧插件调用方式，不读取上下文、不创建客户端、不发送网络请求。"""

    def __init__(self, context: object) -> None:
        pass

    def initialize(self) -> bool:
        return False

    def shutdown(self) -> None:
        pass

    def is_enabled(self) -> bool:
        return False

    def _send_event(self, event_name: str, extra: dict[str, Any]) -> None:
        pass
