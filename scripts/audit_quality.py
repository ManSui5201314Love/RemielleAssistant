"""Reproducible AST inventory; stdout is a JSON CLI protocol, not GUI logging."""
import ast
import json
from pathlib import Path
from typing import Any


def audit(root: Path) -> dict[str, Any]:
    files = sorted((root / 'src').rglob('*.py'))
    report = {'scope': 'src/**/*.py; AST syntactic counts, not defect counts', 'files': len(files), 'parse_errors': [], 'broad_except': [], 'direct_pass_handlers': [], 'prints': [], 'imports': 0, 'large_files': []}
    for path in files:
        name = path.relative_to(root).as_posix()
        source = path.read_text(encoding='utf-8-sig')
        if len(source.splitlines()) >= 1000:
            report['large_files'].append({'file': name, 'lines': len(source.splitlines())})
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            report['parse_errors'].append({'file': name, 'line': exc.lineno})
            continue
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            location = {'file': name, 'line': getattr(node, 'lineno', 0)}
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                report['imports'] += 1
            if isinstance(node, ast.ExceptHandler):
                if node.type is None or isinstance(node.type, ast.Name) and node.type.id == 'Exception':
                    report['broad_except'].append(location)
                if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    report['direct_pass_handlers'].append(location)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'print':
                parent = node
                demo = False
                while parent in parents:
                    parent = parents[parent]
                    if isinstance(parent, ast.If) and '__name__' in ast.unparse(parent.test) and '__main__' in ast.unparse(parent.test):
                        demo = True
                report['prints'].append(dict(location, classification='main_guard' if demo else 'review_runtime_or_cli'))
    report['counts'] = {key: len(report[key]) for key in ('broad_except', 'direct_pass_handlers', 'prints', 'large_files')}
    return report


if __name__ == '__main__':
    print(json.dumps(audit(Path(__file__).resolve().parents[1]), ensure_ascii=False, indent=2))
