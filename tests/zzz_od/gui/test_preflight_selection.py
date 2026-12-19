"""缺项窗口选择明确的条目，保持旧按钮协议。"""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication, QWidget

from zzz_od.gui.dialog.pre_flight_check_dialog import PreFlightCheckDialog


def test_select_issue_and_empty_list():
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    parent.resize(1000, 760)
    dialog = PreFlightCheckDialog(['缺少体力计划', '缺少战斗方案'], parent)
    assert dialog.selected_issue_index == 0
    dialog.issue_list.setCurrentRow(1)
    assert dialog.selected_issue_index == 1
    assert dialog.yesButton.isEnabled()
    empty = PreFlightCheckDialog([], parent)
    assert empty.selected_issue_index == -1
    assert not empty.yesButton.isEnabled()
    parent.close()
    app.processEvents()
