import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from PySide6.QtWidgets import QApplication

from one_dragon_qt.services.app_setting.app_setting_manager import AppSettingManager


class DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_top_level_failure_finishes_with_error_and_manual_retry(self):
        manager = AppSettingManager(SimpleNamespace(factory_manager=SimpleNamespace(plugin_infos=[], plugin_dirs=[])))
        with patch.object(manager, "_discover_providers", side_effect=RuntimeError("broken")):
            manager._scan_worker()
            self.assertFalse(manager.discovery_complete)
            self.app.processEvents()
        self.assertTrue(manager.discovery_complete)
        self.assertTrue(manager.scan_errors)
        manager.discover()
        self.assertEqual(manager.scan_errors, ())
        self.assertEqual(manager.settable_app_ids, set())

    def test_provider_import_error_is_recorded(self):
        manager = AppSettingManager(SimpleNamespace())
        errors = []
        with patch.object(manager, "_load_provider", side_effect=ImportError("broken")):
            manager._try_register_provider(Path("bad_app_setting.py"), None, Path("."), set(), {}, errors)
        self.assertEqual(len(errors), 1)
