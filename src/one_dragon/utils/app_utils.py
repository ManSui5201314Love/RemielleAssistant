import locale
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal

from one_dragon.utils import os_utils

ANSI_ESCAPE_PATTERN = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
LAUNCHER_EXE = 'RemielleAssistant-Launcher.exe'
RUNTIME_LAUNCHER_EXE = 'RemielleAssistant-RuntimeLauncher.exe'
LEGACY_LAUNCHER_EXE = 'OneDragon-Launcher.exe'
LEGACY_RUNTIME_LAUNCHER_EXE = 'OneDragon-RuntimeLauncher.exe'


def find_launcher_path(launcher_type: Literal['launcher', 'runtime']) -> Path | None:
    """优先使用新名称，继续识别已有安装的启动器。"""
    names = (
        (RUNTIME_LAUNCHER_EXE, LEGACY_RUNTIME_LAUNCHER_EXE)
        if launcher_type == 'runtime'
        else (LAUNCHER_EXE, LEGACY_LAUNCHER_EXE)
    )
    root = Path(os_utils.get_work_dir())
    return next((root / name for name in names if (root / name).is_file()), None)


def start_one_dragon(restart: bool) -> None:
    """启动独立的蕾米埃尔小助手进程，重启时在创建进程成功后退出当前程序。"""
    if getattr(sys, 'frozen', False):
        command = [sys.executable]
    else:
        launcher_path = find_launcher_path('launcher') or find_launcher_path('runtime')
        if launcher_path is not None:
            command = [str(launcher_path)]
        else:
            entry = Path(os_utils.get_work_dir()) / 'src' / 'zzz_od' / 'gui' / 'app.py'
            if not entry.is_file():
                raise FileNotFoundError('未找到蕾米埃尔小助手启动器或源码入口')
            command = [sys.executable, str(entry)]
    env = os.environ.copy()
    source_path = str(Path(os_utils.get_work_dir()) / 'src')
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (source_path, env.get('PYTHONPATH', ''))))
    # 重启进程必须重新初始化 PyInstaller，不能复用即将退出的父进程环境。
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    subprocess.Popen(
        command,
        cwd=os_utils.get_work_dir(),
        env=env,
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    if restart:
        sys.exit(0)


def get_exe_version(exe_path: str) -> str:
    """
    获取指定 exe 的版本号（通过 --version 参数）
    Args:
        exe_path: exe 文件路径
    Returns:
        str: 版本号，失败返回空字符串
    """
    try:
        env = os.environ.copy()
        # 版本查询无需提权，也不能复用父启动器的 PyInstaller 临时环境
        env.update({
            '__COMPAT_LAYER': 'RunAsInvoker',
            'PYINSTALLER_RESET_ENVIRONMENT': '1',
        })
        result = subprocess.run(
            [exe_path, '--version'],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=env,
        )
        # 打包后的启动器可能按系统本地编码输出，不应受父进程 UTF-8 模式影响。
        try:
            version_output = result.stdout.decode('utf-8')
        except UnicodeDecodeError:
            version_output = result.stdout.decode(locale.getencoding())
        version_output = ANSI_ESCAPE_PATTERN.sub('', version_output).strip()
        return version_output.rsplit(maxsplit=1)[-1] if version_output else ""
    except Exception:
        return ""


def get_launcher_version() -> str:
    """
    检查当前启动器版本
    Returns:
        str: 版本号
    """
    if getattr(sys, 'frozen', False):
        launcher_path = Path(sys.executable)
    else:
        launcher_path = find_launcher_path('launcher') or find_launcher_path('runtime')
    return get_exe_version(str(launcher_path)) if launcher_path is not None else ''


if __name__ == '__main__':
    print(get_launcher_version())
