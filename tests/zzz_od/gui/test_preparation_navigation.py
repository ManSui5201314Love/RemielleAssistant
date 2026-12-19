"""缺项导航复用现有页面，返回不重建设置或改变账号。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)


def test_route_selected_subpage_and_return(monkeypatch):
    from zzz_od.gui.services.preparation_navigation import open_preparation_issue
    app = QApplication.instance() or QApplication([])
    window = QWidget()
    window.resize(1000, 760)
    window.stackedWidget = QStackedWidget(window)
    source, target, sub = QWidget(), QWidget(), QWidget()
    target.setObjectName('resource_manager_interface')
    sub.setObjectName('resource_management_interface')
    target.stacked_widget = QStackedWidget(target)
    target.stacked_widget.addWidget(sub)
    for widget in (source, target):
        window.stackedWidget.addWidget(widget)
    window.switchTo = window.stackedWidget.setCurrentWidget
    ctx = SimpleNamespace(current_instance_idx=1, run_context=SimpleNamespace(is_busy=False))
    issue = ApplicationIssue('missing_model', '缺少模型', 'weekly', target.objectName(), 'resource_download_interface')
    assert open_preparation_issue(source, ctx, issue)
    assert window.stackedWidget.currentWidget() is target
    assert target.stacked_widget.currentWidget() is sub
    window._preparation_return_bar.return_button.click()
    assert window.stackedWidget.currentWidget() is source
    assert ctx.current_instance_idx == 1
    window.close()
    app.processEvents()


def test_account_changed_return_does_not_restore_old_page():
    from zzz_od.gui.services.preparation_navigation import open_preparation_issue
    app = QApplication.instance() or QApplication([])
    window = QWidget()
    window.resize(1000, 760)
    window.stackedWidget = QStackedWidget(window)
    source, target = QWidget(), QWidget()
    target.setObjectName('tasks_interface')
    target.tasks_page = SimpleNamespace(_selected_id='weekly', _show_setting=Mock())
    window.stackedWidget.addWidget(source)
    window.stackedWidget.addWidget(target)
    window.switchTo = window.stackedWidget.setCurrentWidget
    ctx = SimpleNamespace(current_instance_idx=1, run_context=SimpleNamespace(is_busy=False))
    assert open_preparation_issue(source, ctx, ApplicationIssue('missing_plan', '缺计划', 'weekly'))
    target.tasks_page._show_setting.assert_called_once()
    ctx.current_instance_idx = 2
    window._preparation_return_bar.return_button.click()
    assert window.stackedWidget.currentWidget() is target
    window.close()
    app.processEvents()


def test_unknown_subroute_keeps_source_page():
    from zzz_od.gui.services.preparation_navigation import open_preparation_issue
    app = QApplication.instance() or QApplication([])
    window = QWidget()
    window.stackedWidget = QStackedWidget(window)
    source, target = QWidget(), QWidget()
    target.setObjectName('resource_manager_interface')
    target.stacked_widget = QStackedWidget(target)
    window.stackedWidget.addWidget(source)
    window.stackedWidget.addWidget(target)
    window.switchTo = Mock()
    ctx = SimpleNamespace(current_instance_idx=1, run_context=SimpleNamespace(is_busy=False))
    issue = ApplicationIssue('missing_model', '缺少模型', 'weekly', target.objectName(), 'deleted_page')
    assert not open_preparation_issue(source, ctx, issue)
    window.switchTo.assert_not_called()
    assert window.stackedWidget.currentWidget() is source
    window.close()
    app.processEvents()
