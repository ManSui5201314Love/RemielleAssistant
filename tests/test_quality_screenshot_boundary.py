import __future__

import ast
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class ScreenshotBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse((ROOT / 'src/one_dragon/base/controller/pc_screenshot/pc_screenshot_controller.py').read_text(encoding='utf-8'))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_valid_frame')
        namespace = {}
        # Keep production annotations deferred without importing Windows input APIs.
        exec(compile(ast.Module(body=[method], type_ignores=[]), '<frame-boundary>', 'exec',
                     flags=__future__.annotations.compiler_flag), namespace)
        cls.validate = staticmethod(namespace['_valid_frame'])

    def test_supported_resolutions(self):
        controller = types.SimpleNamespace(standard_width=1920, standard_height=1080)
        for width, height in [(1920,1080),(2560,1440),(3840,2160),(1280,720)]:
            with self.subTest(width=width):
                self.assertTrue(self.validate(controller, types.SimpleNamespace(shape=(height,width,3)), width,height))

    def test_invalid_frames(self):
        controller = types.SimpleNamespace(standard_width=1920, standard_height=1080)
        for shape,width,height in [((0,0,3),1920,1080),((1080,1920,3),1280,720),((1080,2560,3),2560,1080), ((),1920,1080)]:
            with self.subTest(shape=shape):
                self.assertFalse(self.validate(controller, types.SimpleNamespace(shape=shape),width,height))

    def test_rounding_tolerance(self):
        controller = types.SimpleNamespace(standard_width=1920, standard_height=1080)
        self.assertTrue(self.validate(controller,types.SimpleNamespace(shape=(720,1282,3)),1282,720))

if __name__ == '__main__':
    unittest.main()
