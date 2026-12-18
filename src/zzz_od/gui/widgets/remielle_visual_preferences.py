"""读取 Windows 的显示辅助偏好，非 Windows 平台保持常规展示。"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes


def reduce_motion() -> bool:
    """每次开始动画前读取系统偏好，运行中修改系统设置也能生效。"""
    if sys.platform != 'win32':
        return False
    enabled = wintypes.BOOL(True)
    ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(ok) and not enabled.value


def increase_contrast() -> bool:
    """高对比度模式下关闭装饰图，文字与功能仍由原控件呈现。"""
    if sys.platform != 'win32':
        return False

    class HighContrast(ctypes.Structure):
        _fields_ = [('size', wintypes.UINT), ('flags', wintypes.DWORD), ('scheme', wintypes.LPWSTR)]

    settings = HighContrast()
    settings.size = ctypes.sizeof(settings)
    ok = ctypes.windll.user32.SystemParametersInfoW(0x0042, settings.size, ctypes.byref(settings), 0)
    return bool(ok) and bool(settings.flags & 1)


def reduce_transparency() -> bool:
    """遵循 Windows 个性化中的透明效果开关。"""
    if sys.platform != 'win32':
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            return winreg.QueryValueEx(key, 'EnableTransparency')[0] == 0
    except OSError:
        return False
