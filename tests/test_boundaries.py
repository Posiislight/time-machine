import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXECUTION_PLANE = ('actions', 'classifier', 'policy', 'observed', 'gate', 'mcp_client', 'mcp_proxy', 'connections', 'native_maritime', 'control')
FORBIDDEN = {'server', 'workspace', 'static', 'uiapi'}


class BoundaryTests(unittest.TestCase):
    def test_execution_plane_has_no_dashboard_imports(self):
        for name in EXECUTION_PLANE:
            tree = ast.parse((ROOT / f'{name}.py').read_text(encoding='utf-8'))
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported |= {a.name.split('.')[0] for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split('.')[0])
            self.assertFalse(imported & FORBIDDEN, f'{name}.py imports {imported & FORBIDDEN}')


if __name__ == '__main__':
    unittest.main()
