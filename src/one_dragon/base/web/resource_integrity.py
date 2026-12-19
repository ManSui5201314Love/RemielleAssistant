"""固定资源的发布摘要。镜像必须返回相同字节，不从镜像读取校验值。

摘要及大小来自 2026-12-03 GitHub 官方 Release API 的资产元数据。
模型来源：OneDragon-Anything/OneDragon-YOLO，tag zzz_model。
OCR 来源：OneDragon-Anything/OneDragon-Env，tag ppocrv6。
升级资源时必须核实来源并审查本表；未知版本仅允许使用已有本地文件。
"""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ResourceIntegrity:
    sha256: str
    size: int


RESOURCE_INTEGRITY: dict[str, ResourceIntegrity] = {
    'yolov26n-736-lost-void-det-20260630.zip': ResourceIntegrity('08170eb2ac3e167578c01700d9952c82f2b808f85e423bd1e4a3139a40c626b0', 8521510),
    'yolov8n-640-flash-20250906.zip': ResourceIntegrity('aa14732f146f5c18326f992ec276548cff36e8ccd5286f5f059b9779bda8d646', 5118898),
    'yolov8n-640-flash-20250921.zip': ResourceIntegrity('7985899ad431d7841c5e9294d7ea7e516e0d2ee59f4c5b53d7c82424a44b964a', 5113108),
    'yolov8n-736-lost-void-det-20250921.zip': ResourceIntegrity('d2d6149ce7823c034abf03577ba295421fb89e20ebebcef2e8ae3f7c9d9cbc3c', 10528626),
    'yolov8s-736-hollow-zero-event-0126.zip': ResourceIntegrity('c5eac21a5a8810025c8595b3366a2c3f94e9bad4d50efa5d567ecc7564d6813c', 33267044),
    'ppocrv6.zip': ResourceIntegrity('abe2ad83e8b684f4c905619e2271475d921683526dc3b6ab5448d8012f8e24c9', 32575433),
}


def get_resource_integrity(name: str) -> ResourceIntegrity | None:
    """未知资源不自动信任；由下载器返回明确失败，不能绕过摘要校验。"""
    return RESOURCE_INTEGRITY.get(name)
