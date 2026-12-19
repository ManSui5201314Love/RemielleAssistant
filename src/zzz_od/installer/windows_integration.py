"""当前用户的 Windows 安装选项，不在导入时修改系统。"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path

OPTIONS_FILE = '.remielle-options.json'


def read_install_options(target: Path) -> tuple[bool, bool]:
    """读取上次成功应用的选项，新装使用安全默认值。"""
    try:
        data = json.loads((target / OPTIONS_FILE).read_text(encoding='utf-8'))
        return data.get('autostart') is True, data.get('desktop_shortcut', True) is True
    except (OSError, ValueError, AttributeError):
        return False, True


def _powershell(script: str) -> None:
    """使用编码脚本运行系统集成并保留错误信息。"""
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    if result.returncode:
        raise OSError(result.stderr.strip() or result.stdout.strip() or 'Windows 集成失败')


def apply_install_options(target: Path, autostart: bool, desktop_shortcut: bool) -> None:
    """安装成功后应用当前用户选项；失败抛错，调用方可原样重试。"""
    target = target.resolve()
    executable = target / 'RemielleAssistant.exe'
    if not executable.is_file():
        raise ValueError('安装目录缺少 RemielleAssistant.exe')
    def quote(value: str) -> str:
        """转义 PowerShell 单引号字符串。"""
        return "'" + value.replace("'", "''") + "'"
    script = f"""$ErrorActionPreference = 'Stop'
$exe = {quote(str(executable))}
$work = {quote(str(target))}
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$name = 'RemielleAssistant-' + $sid
"""
    script += """$shell = New-Object -ComObject WScript.Shell
$link = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) '蕾米埃尔小助手.lnk'
"""
    if desktop_shortcut:
        script += "$shortcut = $shell.CreateShortcut($link)\nif ((Test-Path -LiteralPath $link) -and $shortcut.TargetPath -ne $exe) { throw '桌面同名快捷方式指向其他程序，未覆盖' }\n"
    if autostart:
        script += """$action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $work
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $sid
$principal = New-ScheduledTaskPrincipal -UserId $sid -LogonType Interactive -RunLevel Highest
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
"""
    else:
        script += "if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $name -Confirm:$false }\n"
    if desktop_shortcut:
        script += "$shortcut = $shell.CreateShortcut($link)\nif ((Test-Path -LiteralPath $link) -and $shortcut.TargetPath -ne $exe) { throw '桌面同名快捷方式指向其他程序，未覆盖' }\n$shortcut.TargetPath = $exe\n$shortcut.WorkingDirectory = $work\n$shortcut.IconLocation = $exe + ',0'\n$shortcut.Save()\n"
    else:
        script += "if (Test-Path -LiteralPath $link) { $shortcut = $shell.CreateShortcut($link); if ($shortcut.TargetPath -eq $exe) { Remove-Item -LiteralPath $link } }\n"
    _powershell(script)
    name: str | None = None
    try:
        descriptor, name = tempfile.mkstemp(prefix='.remielle-options-', suffix='.tmp', dir=target)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump({'autostart': autostart, 'desktop_shortcut': desktop_shortcut}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, target / OPTIONS_FILE)
    finally:
        if name is not None:
            with suppress(OSError):
                Path(name).unlink(missing_ok=True)

class ProcessExitWaiter:
    """持有原生进程句柄，非阻塞等待原进程退出并避免 PID 复用。"""

    def __init__(self, pid: int) -> None:
        """打开同步句柄，不请求终止进程权限。"""
        if pid <= 0:
            raise OSError('进程 PID 必须为正整数')
        import ctypes
        from ctypes import wintypes
        self.kernel: ctypes.WinDLL = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle: int | None = self.kernel.OpenProcess(0x00100000, False, pid)
        if not self.handle and ctypes.get_last_error() != 87:
            raise ctypes.WinError(ctypes.get_last_error())

    def exited(self) -> bool:
        """零超时检测持有的进程是否已退出。"""
        if not self.handle:
            return True
        result = self.kernel.WaitForSingleObject(self.handle, 0)
        if result == 0xFFFFFFFF:
            raise OSError('等待旧进程失败')
        return result == 0

    def close(self) -> None:
        """释放句柄，不影响被观察进程。"""
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
