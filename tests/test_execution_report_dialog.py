import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from PySide6.QtWidgets import QApplication, QWidget

from one_dragon.base.operation.application.execution_history import ExecutionHistory
from zzz_od.gui.dialog.execution_report_dialog import ExecutionReportDialog


class ReportDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_empty_and_corrupt_preserve_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'runs.json'
            parent = QWidget()
            empty = ExecutionReportDialog(ExecutionHistory(path), parent)
            self.assertIn('暂无运行报告', empty.content.toPlainText())
            self.assertTrue(empty.content.isReadOnly())
            path.write_text('{broken', encoding='utf-8')
            corrupt = ExecutionReportDialog(ExecutionHistory(path), parent)
            self.assertIn('原文件已保留', corrupt.content.toPlainText())
            self.assertEqual(path.read_text(encoding='utf-8'), '{broken')
            corrupt._show_report(0)
            self.assertIn('原文件已保留', corrupt.content.toPlainText())
            parent.close()

    def test_switch_and_copy_uses_mock_clipboard(self):
        with tempfile.TemporaryDirectory() as directory:
            history = ExecutionHistory(Path(directory) / 'runs.json')
            first = history.begin('first', 1, 'default')
            history.finish(first, 'completed', '第一轮完成')
            second = history.begin('second', 1, 'default')
            history.task(second, '体力刷本', 1, 'default', 'blocked', '缺体力计划')
            history.finish(second, 'failed', '配置缺失')
            parent = QWidget()
            dialog = ExecutionReportDialog(history, parent)
            self.assertIn('缺体力计划', dialog.content.toPlainText())
            clipboard = Mock()
            with patch('zzz_od.gui.dialog.execution_report_dialog.QApplication.clipboard', return_value=clipboard):
                dialog.yesButton.click()
            clipboard.setText.assert_called_once()
            self.assertIn('缺体力计划', clipboard.setText.call_args.args[0])
            dialog.selector.setCurrentIndex(1)
            self.assertIn('第一轮完成', dialog.content.toPlainText())
            self.assertNotIn('缺体力计划', dialog.content.toPlainText())
            parent.close()
