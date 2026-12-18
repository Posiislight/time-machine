"""The standard action format: every intercepted call becomes one of these. Execution plane."""
import hashlib
import json
import re

SENSITIVE = re.compile(r'password|secret|token|key|authorization|card|cvv|iban|ssn', re.I)
OBJECT_ID = re.compile(r'(?:^|_|-)(?:id|ID)$|[a-z0-9]I[dD]$')   # card_id, tokenId: names an object, isn't the secret itself
MAX_STRING = 16_384
REDACTED = '[redacted]'


def sensitive(name):
    return bool(SENSITIVE.search(str(name))) and not OBJECT_ID.search(str(name))


def redact(value, truncate=True):
    if isinstance(value, dict):
        return {k: (REDACTED if sensitive(k) else redact(v, truncate)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, truncate) for v in value]
    if truncate and isinstance(value, str):
        data = value.encode('utf-8')
        if len(data) > MAX_STRING:
            return data[:MAX_STRING].decode('utf-8', 'ignore') + f'…[truncated {len(data) - MAX_STRING} bytes]'
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def args_hash(server, tool, args):
    return hashlib.sha256(canonical([server, tool, args]).encode('utf-8')).hexdigest()


def normalize(channel, server, tool, args, call_id=None, session=None, lineage=None, idempotency_key=None):
    if not isinstance(args, dict):
        raise ValueError('Tool arguments must be an object')
    if not isinstance(tool, str) or not tool:
        raise ValueError('Tool name required')
    key = 'tm:' + str(idempotency_key) if idempotency_key else args_hash(server, tool, args)
    return {'channel': channel, 'server': server, 'tool': tool, 'args': args, 'args_redacted': redact(args),
            'args_hash': key, 'call_id': call_id, 'session': session, 'lineage': lineage}
