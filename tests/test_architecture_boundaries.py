import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class ArchitectureTests(unittest.TestCase):
    def test_core_has_no_qt_imports(self):
        for path in (ROOT / "src/one_dragon").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                self.assertFalse(any(n.startswith(("one_dragon_qt", "PySide6", "PyQt")) for n in names), str(path))
