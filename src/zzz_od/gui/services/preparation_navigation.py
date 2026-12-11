"""复用现有配置页面，并为跨页处理提供返回原处的入口。"""
from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBar, InfoBarPosition, PushButton

from zzz_od.gui.widgets.remielle_theme import apply_control_skin

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    from zzz_od.context.zzz_context import ZContext


def selected_issue_index(dialog: QWidget, count: int) -> int:
    """旧调用方默认第一项；空列表或非法选择不导航。"""
    selected = getattr(dialog, 'selected_issue_index', 0)
    if not isinstance(selected, int):
        selected = 0
    return selected if 0 <= selected < count else -1


def open_preparation_issue(source: QWidget, ctx: ZContext, issue: ApplicationIssue) -> bool:
    """只定位配置，不提交任务、不修改筛选配置或账号。"""
    if ctx.run_context.is_busy:
        return False
    window = source.window()
    stack = getattr(window, 'stackedWidget', None)
    if stack is None:
        return False
    target = next((stack.widget(i) for i in range(stack.count())
                   if stack.widget(i).objectName() == issue.main_route), None)
    if target is None:
        return False
    inner = getattr(target, 'stacked_widget', None)
    child = None
    if issue.sub_route:
        route = ('resource_management_interface' if issue.sub_route == 'resource_download_interface'
                 else issue.sub_route)
        child = next((inner.widget(i) for i in range(inner.count())
                      if inner.widget(i).objectName() == route), None) if inner is not None else None
        if child is None:
            return False
    previous = stack.currentWidget()
    previous_inner = getattr(previous, 'stacked_widget', None)
    previous_child = previous_inner.currentWidget() if previous_inner is not None else None
    instance_idx = ctx.current_instance_idx
    tasks = getattr(target, 'tasks_page', None)
    if tasks is not None:
        if getattr(tasks, '_selected_id', None) != issue.app_id and not tasks.select_task(issue.app_id):
            return False
    window.switchTo(target)
    if tasks is not None:
        tasks._show_setting()
    if child is not None:
        inner.setCurrentWidget(child)
    if previous is not None and previous is not target:
        old_bar = getattr(window, '_preparation_return_bar', None)
        if old_bar is not None:
            with contextlib.suppress(RuntimeError):
                old_bar.close()
        bar = InfoBar.info('正在处理配置', '', orient=Qt.Orientation.Horizontal,
                           duration=-1, position=InfoBarPosition.TOP, parent=window)
        bar.return_button = PushButton('返回原处', bar)
        bar.addWidget(bar.return_button)
        apply_control_skin(bar)
        window._preparation_return_bar = bar

        def go_back() -> None:
            if ctx.current_instance_idx == instance_idx and stack.indexOf(previous) >= 0:
                window.switchTo(previous)
                if previous_inner is not None and previous_child is not None and previous_inner.indexOf(previous_child) >= 0:
                    previous_inner.setCurrentWidget(previous_child)
            bar.close()

        bar.return_button.clicked.connect(go_back)
    return True
