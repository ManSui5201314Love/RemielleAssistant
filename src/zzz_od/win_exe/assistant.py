"""完整发行版的原生入口，不隐式克隆仓库或运行上游安装器。"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from zzz_od.branding import APP_NAME, APP_VERSION


def main() -> int:
    parser = argparse.ArgumentParser(description=f'{APP_NAME} {APP_VERSION}')
    parser.add_argument('--version', action='store_true')
    parser.add_argument('--ui-smoke', type=Path, help='仅检查界面，不初始化游戏控制器')
    args = parser.parse_args()
    if args.version:
        if sys.stdout is not None:
            print(f'{APP_NAME} {APP_VERSION}')
        return 0
    from one_dragon.utils import os_utils
    directory = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[3]
    os_utils.set_work_dir(directory)
    os.chdir(directory)
    if args.ui_smoke:
        from PySide6.QtWidgets import QApplication

        from zzz_od.gui.release_check import check_release_ui
        app = QApplication.instance() or QApplication([])
        try:
            result = check_release_ui(args.ui_smoke.parent)
        except Exception:
            import traceback
            result = {'success': False, 'error': traceback.format_exc()}
        args.ui_smoke.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        app.quit()
        return 0 if result['success'] else 1
    from zzz_od.gui.app import main as run_app
    run_app()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
