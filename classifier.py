"""Decide what a tool call is likely to do. Hints may only make it more cautious. Execution plane."""
import re

CATEGORIES = ('read', 'create', 'update', 'delete', 'publish', 'send', 'financial', 'machine', 'composite', 'unknown')
RANK = {'read': 0, 'create': 1, 'update': 2, 'delete': 3, 'unknown': 3, 'composite': 3, 'machine': 3,
        'publish': 4, 'send': 5, 'financial': 6}
NAME_HINTS = (
    (re.compile(r'pay|refund|charge|purchase|transfer', re.I), 'financial'),
    (re.compile(r'send|email|message', re.I), 'send'),
    (re.compile(r'publish|share|invite', re.I), 'publish'),
    (re.compile(r'delete|remove|trash', re.I), 'delete'),
)


def cautious(current, hinted):
    if RANK[hinted] > RANK[current] or (RANK[hinted] == RANK[current] and current == 'unknown'):
        return hinted
    return current


def classify(server, tool, args, meta=None, native=None, pattern=None, trusted=()):
    entry = ((native or {}).get(server) or {}).get(tool)
    if entry:
        category = entry['category'](args) if callable(entry['category']) else entry['category']
        resources = entry['resources'](args) if entry.get('resources') else []
        return {'category': category, 'confidence': 'native', 'resources': resources, 'pattern_id': None}
    if pattern:
        return {'category': pattern['category'], 'confidence': 'pattern', 'resources': [], 'pattern_id': pattern.get('id')}
    annotations = (meta or {}).get('annotations') or {}
    category, hinted = 'unknown', False
    if annotations.get('readOnlyHint') is True and server in trusted:
        category, hinted = 'read', True
    if annotations.get('destructiveHint') is True:
        category, hinted = cautious(category, 'delete'), True
    for pattern_rx, cat in NAME_HINTS:
        if pattern_rx.search(tool):
            category, hinted = cautious(category, cat), True
    return {'category': category, 'confidence': 'hinted' if hinted else 'unknown', 'resources': [], 'pattern_id': None}
