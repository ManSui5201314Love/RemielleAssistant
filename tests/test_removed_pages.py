import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class RemovedPageTests(unittest.TestCase):
    def test_removed_page_sources(self):
        for path in ("src/zzz_od/gui/view/home/home_interface.py", "src/one_dragon_qt/view/plugin/plugin_interface.py", "src/one_dragon_qt/services/plugin_cover_service.py"):
            self.assertFalse((ROOT / path).exists())

    def test_no_navigation_or_startup_market(self):
        for path in ("src/zzz_od/gui/app.py", "src/zzz_od/gui/view/remielle_tools_interface.py", "src/one_dragon_qt/services/resource_update_coordinator.py", "src/one_dragon_qt/windows/main_app_window_base.py"):
            source = (ROOT / path).read_text(encoding="utf-8")
            for removed in ("PluginInterface", "PluginCoverService", "PluginUpdateProvider", "壁纸模式", "plugin_interface"):
                self.assertNotIn(removed, source)

    def test_offline_tools_widget(self):
        import os
        import sys
        from types import SimpleNamespace
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        sys.path.insert(0, str(ROOT / "src"))
        from PySide6.QtWidgets import QApplication

        from zzz_od.gui.view.remielle_tools_interface import RemielleToolsInterface
        app = QApplication.instance() or QApplication([])
        widget = RemielleToolsInterface(SimpleNamespace(env_config=SimpleNamespace(developer_mode=False)))
        self.assertNotIn("plugin_interface", widget.buttons)
        self.assertNotIn("home_interface", widget.buttons)
        self.assertIn("resource_manager_interface", widget.buttons)
        widget.close()
        app.processEvents()
