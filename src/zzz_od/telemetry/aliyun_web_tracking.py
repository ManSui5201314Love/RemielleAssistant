"""旧遥测客户端的无网络兼容层；不保留任何上报地址或请求实现。"""
from typing import Any


class AliyunWebTrackingClient:
    def __init__(self, endpoint: str) -> None:
        pass

    def send(self, event_name: str, properties: dict[str, Any]) -> None:
        pass
