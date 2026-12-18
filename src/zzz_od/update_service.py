"""本产品正式发行检查与校验下载，不依赖 Qt，也不上传使用数据。"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import requests

from one_dragon.utils.http_utils import HttpDownloadProgress, download_file
from one_dragon.utils.log_utils import log
from zzz_od.branding import APP_VERSION

REPOSITORY = 'https://github.com/ManSui5201314Love/RemielleAssistant'
LATEST_RELEASE_API = 'https://api.github.com/repos/ManSui5201314Love/RemielleAssistant/releases/latest'
MAX_METADATA_BYTES = 256 * 1024
MAX_INSTALLER_BYTES = 2 * 1024 * 1024 * 1024


class UpdateError(RuntimeError):
    """版本信息或安装包无法安全用于更新。"""


class UpdateCancelled(UpdateError):
    """用户取消了本次请求，不代表检查或下载成功。"""


@dataclass(frozen=True, slots=True)
class ReleaseAsset:
    """来自本仓 GitHub HTTPS 元数据的安装包摘要。"""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class ReleaseInfo:
    """可展示的正式发布；没有可信安装包时仅允许查看说明。"""

    version: str
    title: str
    notes: str
    html_url: str
    published_at: str
    installer: ReleaseAsset | None


def version_tuple(version: str) -> tuple[int, int, int]:
    """按数值比较正式三段版本，不把预览版、分支名当成发行版。"""
    if not isinstance(version, str) or not re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', version):
        raise ValueError('版本号必须是三段正式版本')
    major, minor, patch = version.split('.')
    return int(major), int(minor), int(patch)


def _release_order(version: str) -> tuple[int, int, int, int]:
    """0.9.0 引入原生核心。保留此前 0.25.x 到 0.33.x 的旧发行序列。"""
    major, minor, patch = version_tuple(version)
    previous = major == 0 and (minor < 9 or 25 <= minor <= 33)
    return major, 0 if previous else 1, minor, patch


def is_newer(remote: str, current: str = APP_VERSION) -> bool:
    """只提示更高的正式版，避免把测试构建降级。"""
    return _release_order(remote) > _release_order(current)


def parse_release(data: object) -> ReleaseInfo:
    """校验仓库、正式标签和安装包；未经校验的链接不会进入执行路径。"""
    if not isinstance(data, dict) or data.get('draft') is not False or data.get('prerelease') is not False:
        raise UpdateError('版本信息不是已发布的正式版本')
    tag = data.get('tag_name')
    if not isinstance(tag, str):
        raise UpdateError('发行标签缺失')
    version = tag.removeprefix('v')
    try:
        version_tuple(version)
    except ValueError as error:
        raise UpdateError('发行标签不是有效的正式版本号') from error
    if data.get('html_url') != f'{REPOSITORY}/releases/tag/{tag}':
        raise UpdateError('发行页不属于蕾米埃尔小助手仓库')
    assets = data.get('assets')
    if not isinstance(assets, list):
        raise UpdateError('发行附件列表无效')
    name = f'RemielleAssistant-Setup-{version}.exe'
    candidates = [item for item in assets if isinstance(item, dict) and item.get('name') == name]
    if len(candidates) > 1:
        raise UpdateError('发行中存在重复安装包，请到仓库反馈')
    installer = None
    if candidates:
        item = candidates[0]
        digest, size = item.get('digest'), item.get('size')
        url = f'{REPOSITORY}/releases/download/{tag}/{name}'
        if (item.get('browser_download_url') == url
                and type(size) is int and 0 < size <= MAX_INSTALLER_BYTES
                and isinstance(digest, str) and re.fullmatch(r'sha256:[0-9a-fA-F]{64}', digest)):
            installer = ReleaseAsset(name, url, size, digest[7:].lower())
    notes = data.get('body') or ''
    title = data.get('name') or f'蕾米埃尔小助手 {version}'
    published = data.get('published_at') or ''
    if not all(isinstance(value, str) for value in (notes, title, published)):
        raise UpdateError('发行说明格式无效')
    return ReleaseInfo(version, title[:200], notes[:50000], data['html_url'], published[:40], installer)


def verify_installer(asset: ReleaseAsset, path: Path) -> None:
    """每次交给 Windows 执行前重新检查大小和内容，拒绝损坏缓存。"""
    if path.is_symlink() or not path.is_file() or path.name != asset.name:
        raise UpdateError('安装包路径校验失败，请重新下载')
    with path.open('rb') as stream:
        size = path.stat().st_size
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if size != asset.size or digest != asset.sha256:
        raise UpdateError('安装包大小或 SHA-256 校验失败，请重新下载')


def installer_command(release: ReleaseInfo, path: Path, target: Path, pid: int) -> list[str]:
    """只交接已标记的本产品安装，源码目录不能被安装器覆盖。"""
    if release.installer is None:
        raise UpdateError('本次发行缺少可验证的安装包')
    verify_installer(release.installer, path)
    try:
        marker = json.loads((target / '.remielle-install.json').read_text(encoding='utf-8'))
        if not isinstance(marker, dict) or marker.get('app') != 'RemielleAssistant':
            raise ValueError('不是本产品安装')
    except (OSError, ValueError) as error:
        raise UpdateError('当前不是可原地升级的安装目录，请到发行页下载后另行安装') from error
    if type(pid) is not int or pid <= 0:
        raise UpdateError('当前进程编号无效')
    return [str(path), '--upgrade-target', str(target.resolve()), '--wait-for-pid', str(pid)]


class UpdateService:
    """请求可在后台线程执行，所有写入均使用已有校验下载器。"""

    def __init__(self, proxy: str | None = None) -> None:
        self.proxy: str | None = proxy

    def fetch_latest(self, cancel: Event | None = None) -> ReleaseInfo:
        """匿名检查本仓最新正式发行；网络错误不会伪装成已是最新。"""
        if cancel is not None and cancel.is_set():
            raise UpdateCancelled('已取消版本检查')
        try:
            with requests.get(
                LATEST_RELEASE_API,
                headers={'Accept': 'application/vnd.github+json',
                         'User-Agent': f'RemielleAssistant/{APP_VERSION}',
                         'X-GitHub-Api-Version': '2022-11-28'},
                proxies={'http': self.proxy, 'https': self.proxy} if self.proxy else None,
                timeout=(5, 8), stream=True,
            ) as response:
                if response.status_code == 404:
                    raise UpdateError('仓库暂时没有可用的正式发行，请稍后重试')
                if response.status_code in (403, 429):
                    raise UpdateError('GitHub 暂时限制了检查频率，请稍后重试')
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_content(16384):
                    if cancel is not None and cancel.is_set():
                        raise UpdateCancelled('已取消版本检查')
                    body.extend(chunk)
                    if len(body) > MAX_METADATA_BYTES:
                        raise UpdateError('版本元数据过大，已停止检查')
                return parse_release(json.loads(body))
        except requests.RequestException as error:
            raise UpdateError('网络连接失败，未能检查 GitHub 版本。可在工具箱重试。') from error
        except (ValueError, UnicodeError) as error:
            raise UpdateError('GitHub 版本响应无法解析，请稍后重试') from error

    def download(self, release: ReleaseInfo, cache_dir: Path, signal: dict[str, str | None],
                 progress: Callable[[float, str], None] | None = None) -> Path:
        """取消或校验失败时不返回执行路径，保留原有可用安装包。"""
        if signal.get('signal') == 'cancel':
            raise UpdateCancelled('已取消更新下载')
        asset = release.installer
        if asset is None:
            raise UpdateError('本次发行缺少安装包摘要，请在发行页查看发布状态')
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / asset.name
        if path.is_file():
            try:
                verify_installer(asset, path)
                return path
            except UpdateError:
                # 无效缓存交给原子下载器替换，不能执行，也不提前删除用户文件。
                log.info('更新缓存校验未通过，将重新下载：%s', path.name)
        failures: list[str] = []

        def on_status(status: HttpDownloadProgress) -> None:
            """保存下载器的实际失败信息供界面展示。"""
            if status.phase == 'failed':
                failures.append(status.message)

        success = download_file(asset.url, str(path), proxy=self.proxy,
                                progress_signal=signal, progress_callback=progress,
                                status_callback=on_status,
                                expected_sha256=asset.sha256, expected_size=asset.size)
        if signal.get('signal') == 'cancel':
            raise UpdateCancelled('已取消更新下载')
        if not success:
            raise UpdateError(f'更新包下载或校验失败：{failures[-1] if failures else "请检查网络后重试"}')
        verify_installer(asset, path)
        return path
