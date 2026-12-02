"""Decide what a tool call is likely to do. Hints may only make it more cautious. Execution plane.

Names are split into words (snake_case, kebab-case, camelCase) and matched word by word, never as substrings:
'transfer_file' is not a payment and 'list_messages' is not a send. A name that starts with a read verb
(get, list, search, ...) takes no name hint at all and stays 'unknown' (recorded, not held) unless the server
is trusted and says it is read-only; only annotations can make it more cautious.
"""
import re

CATEGORIES = ('read', 'create', 'update', 'delete', 'publish', 'send', 'financial', 'machine', 'composite', 'unknown')
RANK = {'read': 0, 'create': 1, 'update': 2, 'delete': 3, 'unknown': 3, 'composite': 3, 'machine': 3,
        'publish': 4, 'send': 5, 'financial': 6}

READ_VERBS = {'get', 'list', 'search', 'read', 'fetch', 'describe', 'find', 'query', 'view', 'show', 'count', 'lookup',
              'check', 'preview', 'download', 'export', 'peek', 'browse', 'inspect', 'status'}
FINANCIAL_VERBS = {'pay', 'refund', 'charge', 'purchase', 'buy', 'checkout', 'book', 'subscribe', 'order', 'reorder', 'invoice', 'tip', 'donate'}
FINANCIAL_NOUNS = {'payment', 'payments', 'order', 'purchase', 'booking', 'reservation', 'invoice', 'checkout', 'subscription', 'charge', 'refund'}
MONEY_NOUNS = {'money', 'funds', 'fund', 'payment', 'balance', 'crypto', 'usd', 'eur', 'gbp', 'wire', 'credit'}
COMMIT_VERBS = {'place', 'submit', 'create', 'confirm', 'complete', 'make', 'execute', 'finalize', 'process', 'approve'}
SEND_VERBS = {'send', 'reply', 'forward', 'post', 'tweet', 'notify', 'email', 'message', 'broadcast', 'dm', 'sms', 'text', 'mail', 'respond'}
PUBLISH_VERBS = {'publish', 'share', 'invite', 'deploy', 'release', 'announce'}
DELETE_VERBS = {'delete', 'remove', 'trash', 'drop', 'purge', 'destroy', 'erase', 'wipe', 'truncate', 'unsubscribe', 'cancel', 'revoke'}


def words(name):
    spaced = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(name or ''))
    return [w for w in re.split(r'[^a-zA-Z0-9]+', spaced.lower()) if w]


def name_hint(tool):
    """The most cautious category the tool's name suggests, or None."""
    parts = words(tool)
    if not parts or parts[0] in READ_VERBS:
        return None
    verb, rest = parts[0], set(parts[1:])
    every = set(parts)
    if (verb in FINANCIAL_VERBS or (verb in COMMIT_VERBS and rest & FINANCIAL_NOUNS)
            or (verb == 'transfer' and rest & MONEY_NOUNS) or every & {'payment', 'payments', 'checkout', 'refund'}):
        return 'financial'
    if verb in SEND_VERBS or (verb in COMMIT_VERBS and rest & {'email', 'message', 'mail', 'sms', 'post', 'tweet'}):
        return 'send'
    if verb in PUBLISH_VERBS:
        return 'publish'
    if verb in DELETE_VERBS:
        return 'delete'
    return None


# Kept for callers that scan free text (auto-run's risk check): whole words only.
NAME_HINTS = (
    (re.compile(r'\b(?:pay(?:ment)?s?|refund|charge|purchase|transfer)\b', re.I), 'financial'),
    (re.compile(r'\b(?:send|email|message)\b', re.I), 'send'),
    (re.compile(r'\b(?:publish|share|invite)\b', re.I), 'publish'),
    (re.compile(r'\b(?:delete|remove|trash)\b', re.I), 'delete'),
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
    hint = name_hint(tool)
    if hint:
        category, hinted = cautious(category, hint), True
    return {'category': category, 'confidence': 'hinted' if hinted else 'unknown', 'resources': [], 'pattern_id': None}
