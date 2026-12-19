"""只查设置名称和分组；不遍历输入框、配置值或凭据。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import ExpandSettingCard, SettingCard, SettingCardGroup

from one_dragon_qt.widgets.setting_card.help_card import HelpCard


@dataclass(frozen=True, slots=True)
class SettingMatch:
    page: int
    title: str
    group: str = ''
    card: SettingCard | None = None


# 页面按需创建。未打开时只提供固定入口，动态字段要等所在页面按配置决定可见性。
_LAZY_TITLES = {
    'setting_game_interface': (
        '输入方式', '切换 HDR 状态', '后台模式（测试版）', 'Overlay 调试面板',
        '启动参数', '窗口尺寸', '全屏', '无边框窗口', '显示器序号', '高级参数', '键盘按键', '手柄按键',
    ),
    'setting_env_interface': (
        '截图方法', '开发者模式', '复制截图到剪贴板', 'Pip源', '网络代理',
        '开始运行', '停止运行', '游戏截图', '调试按钮',
    ),
    'setting_push_interface': (
        '自定义通知标题', '通知中附带图片', '代理设置', '测试通知方式', '通知方式',
    ),
    'setting_custom_interface': ('界面语言', '界面主题', '动态渐变', '自定义主题色', '主页背景类型', '自定义主页背景'),
}
_ALIASES = {
    '窗口尺寸': '分辨率 窗口大小 1080p',
    '动态渐变': '动画 动效 粉色 流动 低配 节能',
    '界面主题': '浅色 深色 黑色 白色 暗色 亮色 夜间 跟随系统 皮肤',
    '截图方法': '截图方式 捕获 printwindow bitblt',
    '开始运行': '启动 暂停 恢复 快捷键 热键',
    '停止运行': '结束 终止 快捷键 热键',
    '游戏截图': '截屏 快捷键 热键',
    '网络代理': '下载 加速 proxy github 个人代理 免费代理',
    'Pip源': 'pip 镜像 下载源 测速',
    '后台模式（测试版）': '后台运行 虚拟手柄',
    '通知方式': '推送渠道 邮件 邮箱 webhook',
    'Overlay 调试面板': 'overlay 悬浮窗',
    '手柄按键': 'xbox ds4',
}


def _normal(text: str) -> str:
    return ''.join(text.casefold().split())


def group_of(card: QWidget, page: QWidget) -> ExpandSettingCard | None:
    ancestor = card.parentWidget()
    while ancestor is not None and ancestor is not page:
        if isinstance(ancestor, ExpandSettingCard):
            return ancestor
        ancestor = ancestor.parentWidget()
    return None


def available(card: QWidget, page: QWidget) -> bool:
    """忽略分类页本身被堆栈隐藏的状态，尊重页内的所有条件隐藏。"""
    while card is not page:
        # 页面刚按需创建时滚动容器还没有收到 Show；只有显式隐藏才是条件限制。
        hidden = card.isHidden() and card.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
        if hidden or card.parentWidget() is None:
            return False
        card = card.parentWidget()
    return True


def settings_in(page: QWidget, index: int) -> list[SettingMatch]:
    if not getattr(page, '_init', True) and page.objectName() in _LAZY_TITLES:
        return [SettingMatch(index, title) for title in _LAZY_TITLES[page.objectName()]]
    found: list[SettingMatch] = []
    for card in page.findChildren(SettingCard):
        if isinstance(card, HelpCard) or not available(card, page):
            continue
        title = re.sub(r'<[^>]+>', '', card.titleLabel.text()).strip(' *')
        if not title:
            continue
        group = group_of(card, page)
        if group is not None and group.card is not card:
            section = group.card.titleLabel.text()
        else:
            parent = (group or card).parentWidget()
            section = parent.titleLabel.text() if isinstance(parent, SettingCardGroup) else ''
        found.append(SettingMatch(index, title, section, card))
    return found


def search_settings(query: str, entries: list[SettingMatch], categories: list[str]) -> list[SettingMatch]:
    words = query.casefold().split()

    def rank(item: SettingMatch) -> int:
        title = _normal(item.title)
        if title == _normal(query):
            return 0
        if title.startswith(_normal(query)):
            return 1
        if all(word in title for word in words):
            return 2
        text = _normal(' '.join((item.title, item.group, categories[item.page],
                                 _ALIASES.get(item.title, ''), _ALIASES.get(item.group, ''))))
        return 3 if all(word in text for word in words) else 4

    groups: list[list[SettingMatch]] = [[], [], [], [], []]
    for entry in entries:
        groups[rank(entry)].append(entry)
    return groups[0] + groups[1] + groups[2] + groups[3]
