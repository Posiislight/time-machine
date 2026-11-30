"""List an upstream's tools and their argument names (read-only: initialize + tools/list).

python scripts/mcp_tools.py maritime
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import connections
from mcp_client import McpClient

conn = connections.load(ROOT / 'connections.json')
up = conn['upstreams'][sys.argv[1]]
for tool in McpClient(up['url'], up.get('headers')).list_tools():
    props = (tool.get('inputSchema') or {}).get('properties') or {}
    print(tool['name'], sorted(props), json.dumps(tool.get('annotations') or {}))
