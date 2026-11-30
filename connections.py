"""Upstream MCP servers, trusted servers and policy settings. Secrets live in this file, never in SQLite.

python connections.py init    writes a template connections.json (owner-only where the OS allows)
"""
import copy
import json
import os
import sys
import urllib.parse
from pathlib import Path

DEFAULTS = {'upstreams': {}, 'trusted': [], 'policy': {}, 'observed_ttl': 30, 'ai_model': None}
TEMPLATE = {'upstreams': {'maritime': {'url': 'https://mcp.maritime.sh/mcp',
                                       'headers': {'Authorization': 'Bearer <your Maritime key>'}}},
            'trusted': [], 'policy': {'hold_seconds': 20, 'max_sends': 20, 'max_deletes': 50, 'spend_cap': None},
            'observed_ttl': 30, 'ai_model': None}


def _url_ok(url):
    """https to any host, or plain http only to 127.0.0.1; never with userinfo (user:pw@host tricks)."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    if parts.username is not None or parts.password is not None:
        return False
    if parts.scheme == 'https':
        return bool(host)
    return parts.scheme == 'http' and host == '127.0.0.1'


def load(path):
    path = Path(path)
    if not path.exists():
        return copy.deepcopy(DEFAULTS)
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('connections.json must be a JSON object')
    out = {**copy.deepcopy(DEFAULTS), **data}
    for name, up in out['upstreams'].items():
        if not isinstance(name, str) or not name.isidentifier():
            raise ValueError(f'Upstream name {name!r} must be a simple identifier')
        url = up.get('url') if isinstance(up, dict) else None
        if not isinstance(url, str) or not _url_ok(url):
            raise ValueError(f'Upstream {name}: url must be https:// (or http://127.0.0.1 for local servers)')
        headers = up.get('headers', {})
        if not isinstance(headers, dict) or not all(isinstance(k, str) and isinstance(v, str) and '\n' not in v for k, v in headers.items()):
            raise ValueError(f'Upstream {name}: headers must be text')
        if any('<' in v for v in headers.values()):
            raise ValueError(f'Upstream {name}: replace the placeholder header values in connections.json')
    if not isinstance(out['trusted'], list) or not isinstance(out['policy'], dict):
        raise ValueError('trusted must be a list and policy an object')
    return out


def public(conn):
    return [{'name': n, 'url': u['url']} for n, u in conn['upstreams'].items()]


def write_template(path):
    path = Path(path)
    if path.exists():
        return False
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(TEMPLATE, f, indent=2)
    return True


if __name__ == '__main__' and sys.argv[1:] == ['init']:
    target = Path(os.environ.get('TIME_MACHINE_CONNECTIONS') or Path(__file__).resolve().parent / 'connections.json')
    print(('Wrote ' if write_template(target) else 'Already exists: ') + str(target))
