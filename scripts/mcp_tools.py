"""List an upstream's tools and their argument names (read-only: initialize + tools/list).

python scripts/mcp_tools.py maritime
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import connections
from mcp_client import McpClient

USAGE = 'usage: python scripts/mcp_tools.py <upstream-name>'


def main(argv, path=ROOT / 'connections.json'):
    path = Path(path)
    if not path.exists():
        print('No connections.json — run: python connections.py init, then add your key')
        return 1
    conn = connections.load(path)
    ups = conn.get('upstreams') or {}
    if len(argv) < 2:
        print(USAGE)
        return 1
    if argv[1] not in ups:
        print(f'Unknown upstream {argv[1]!r}. Known: {", ".join(sorted(ups)) or "(none)"}')
        return 1
    up = ups[argv[1]]
    for tool in McpClient(up['url'], up.get('headers')).list_tools():
        props = (tool.get('inputSchema') or {}).get('properties') or {}
        print(tool['name'], sorted(props), json.dumps(tool.get('annotations') or {}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
