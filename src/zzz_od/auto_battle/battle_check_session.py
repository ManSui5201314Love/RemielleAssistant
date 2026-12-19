"""同一次自动战斗识别的写入权限。"""

import threading


class BattleCheckSession:
    """仅在检查有效性和提交结果时持锁，暂停无需等模型、OCR 或音频设备。"""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.active: bool = True

    def close(self) -> None:
        with self.lock:
            self.active = False
