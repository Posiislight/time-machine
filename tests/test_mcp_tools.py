import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('mcp_tools_script', ROOT / 'scripts' / 'mcp_tools.py')
mcp_tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mcp_tools)


def run(argv, path):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = mcp_tools.main(argv, path)
    return code, out.getvalue()


class McpToolsTests(unittest.TestCase):
    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run(['x', 'maritime'], Path(d) / 'connections.json')
        self.assertEqual(code, 1)
        self.assertIn('No connections.json', out)

    def test_missing_and_unknown_name(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'connections.json'
            p.write_text(json.dumps({'upstreams': {'maritime': {'url': 'https://example.com/mcp'}}}), encoding='utf-8')
            code, out = run(['x'], p)
            self.assertEqual(code, 1)
            self.assertIn('usage', out)
            code, out = run(['x', 'nope'], p)
            self.assertEqual(code, 1)
            self.assertIn('maritime', out)


if __name__ == '__main__':
    unittest.main()
