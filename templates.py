"""Recovery templates: argument values may only point at recorded data. No code, no invented literals."""
import re

from actions import REDACTED

REF = re.compile(r'^\{\{(?:(args|response)\.([^{}]+)|(before|after)\.([^{}]+)|(added|removed))\}\}$')


def is_ref(value):
    return isinstance(value, str) and REF.match(value) is not None


def _leaves(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _leaves(v)
    elif isinstance(value, list):
        for v in value:
            yield from _leaves(v)
    else:
        yield value


def validate(args, schema=None):
    if not isinstance(args, dict):
        return ['Arguments must be an object']
    schema = schema or {}
    props = schema.get('properties') or {}
    problems = []
    for name, value in args.items():
        if props and name not in props:
            problems.append(f'Unknown argument {name}')
            continue
        prop = props.get(name) or {}
        enum = (prop.get('enum') or []) + ((prop.get('items') or {}).get('enum') or [])
        for leaf in _leaves(value):
            if not (is_ref(leaf) or (isinstance(leaf, str) and leaf in enum)):
                problems.append(f'Argument {name} has a value that was not recorded: {leaf!r}')
    for name in schema.get('required') or []:
        if name not in args:
            problems.append(f'Missing required argument {name}')
    return problems


def context(effect):
    before, after = effect.get('before') or {}, effect.get('after') or {}
    added, removed = [], []
    for key in sorted(set(before) | set(after)):
        b, a = before.get(key), after.get(key)
        if isinstance(b, list) or isinstance(a, list):
            b, a = b or [], a or []
            added += [x for x in a if x not in b]
            removed += [x for x in b if x not in a]
    return {'args': effect.get('args_redacted') or {}, 'response': effect.get('response') or {},
            'before': before, 'after': after, 'added': added, 'removed': removed}


def _path(obj, path):
    for part in path.split('.'):
        if isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        elif isinstance(obj, dict) and part in obj:
            obj = obj[part]
        else:
            raise ValueError(f'Recorded value missing: {path}')
    return obj


def _unusable(value):
    return any(leaf == REDACTED or (isinstance(leaf, str) and '…[truncated' in leaf) for leaf in _leaves(value))


def _resolve(ref, ctx):
    m = REF.match(ref)
    if m.group(1):
        value = _path(ctx[m.group(1)], m.group(2))
    elif m.group(3):
        if m.group(4) not in ctx[m.group(3)]:
            raise ValueError(f'Recorded value missing: {m.group(3)}.{m.group(4)}')
        value = ctx[m.group(3)][m.group(4)]
    else:
        value = ctx[m.group(5)]
    if _unusable(value):
        raise ValueError('A recorded value needed for this step was redacted or truncated')
    return value


def render(value, ctx):
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    return _resolve(value, ctx) if is_ref(value) else value
