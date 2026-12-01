"""Pure state operations over a dict of documents: apply, precondition checks and inverse generation.

An operation touches one field of one document. There are three kinds:
  create  a new document (its inverse is a compensating status change, never a silent delete)
  set     one field to a value; the previous value is recorded so the inverse can restore it
  incr    one numeric field by a delta; the inverse is the opposite delta, so independent changes to the same field survive
"""
import copy

NONNEG = {'available', 'reserved', 'damaged', 'qty'}
TOMBSTONES = {'voided', 'cancelled', 'discarded', 'released'}
MISSING = object()


def label(op):
    return f"{op['path']}.{op['field']}" if op.get('field') else op['path']


def create(path, doc, void_field='status', void_to='voided', allow=None, irreversible_if=()):
    return {'op': 'create', 'path': path, 'value': doc, 'void': {'field': void_field, 'to': void_to,
            'allow': list(allow if allow is not None else [doc.get(void_field)]), 'irreversible_if': list(irreversible_if)}}


def set_(path, field, value):
    return {'op': 'set', 'path': path, 'field': field, 'value': value}


def incr(path, field, delta):
    return {'op': 'incr', 'path': path, 'field': field, 'delta': delta}


def check_forward(docs, op):
    kind, path = op['op'], op['path']
    if kind == 'create':
        return ('conflict', f'{path} already exists') if path in docs else ('ok', '')
    if path not in docs:
        return 'conflict', f'{path} does not exist'
    if kind == 'incr':
        value = docs[path].get(op['field'], 0) + op['delta']
        if op['field'] in NONNEG and value < 0:
            return 'conflict', f"{label(op)} would go below zero ({value})"
    return 'ok', ''


def apply(docs, op):
    """Apply a forward or inverse op to docs in place and return (before, after) for the touched value."""
    kind, path = op['op'], op['path']
    if kind == 'create':
        docs[path] = copy.deepcopy(op['value'])
        return None, copy.deepcopy(op['value'])
    doc = docs[path]
    old = doc.get(op['field'], MISSING)
    if kind == 'set':
        doc[op['field']] = copy.deepcopy(op['value'])
        return (None if old is MISSING else old), op['value']
    new = (0 if old is MISSING else old) + op['delta']
    doc[op['field']] = new
    return (0 if old is MISSING else old), new


def normalise(docs, op):
    """Record the previous value on a set op before it is applied, so the inverse is exact."""
    op = copy.deepcopy(op)
    if op['op'] == 'set':
        op['prev'] = docs.get(op['path'], {}).get(op['field'])
    return op


def invert(op):
    """The inverse operation, with its preconditions. Created documents are voided, never deleted."""
    kind = op['op']
    if kind == 'set':
        return {'op': 'set', 'path': op['path'], 'field': op['field'], 'value': op['prev'], 'expect': op['value'], 'allow': [op['value']]}
    if kind == 'incr':
        return {'op': 'incr', 'path': op['path'], 'field': op['field'], 'delta': -op['delta']}
    void = op['void']
    return {'op': 'set', 'path': op['path'], 'field': void['field'], 'value': void['to'], 'expect': op['value'].get(void['field']),
            'allow': void['allow'], 'irreversible_if': void['irreversible_if'], 'void': True}


def check_inverse(docs, op):
    """('ok'|'noop'|'conflict'|'irreversible', detail). Never writes."""
    path = op['path']
    if path not in docs:
        return 'conflict', f'{path} no longer exists'
    if op['op'] == 'incr':
        value = docs[path].get(op['field'], 0) + op['delta']
        if op['field'] in NONNEG and value < 0:
            return 'conflict', f"{label(op)} would go below zero ({value})"
        return 'ok', ''
    current = docs[path].get(op['field'], MISSING)
    if current in op.get('irreversible_if', []):
        return 'irreversible', f"{label(op)} is {current!r}: the external effect already happened"
    if current in op.get('allow', [op.get('expect')]):
        return 'ok', ''
    if current == op['value']:
        return 'noop', f"{label(op)} is already {op['value']!r}"
    shown = 'missing' if current is MISSING else repr(current)
    return 'conflict', f"{label(op)} is now {shown}; the agent left {op.get('expect')!r}. Someone else changed it, so it was not overwritten"


def evidence(op, before, after):
    if op['op'] == 'incr':
        return f"{label(op)}: {before} -> {after} ({op['delta']:+g})"
    return f"{label(op)}: {before!r} -> {after!r}"


def flatten(op, before, after):
    return label(op), before, after


def tombstoned(doc):
    return isinstance(doc, dict) and doc.get('status') in TOMBSTONES
