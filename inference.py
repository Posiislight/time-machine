"""Deterministic inverse inference from sibling tools on the same server. No model."""
PAIRS = {'create': ('delete', 'remove'), 'add': ('remove', 'delete'), 'insert': ('delete',), 'attach': ('detach',),
         'enable': ('disable',), 'disable': ('enable',), 'archive': ('unarchive',), 'star': ('unstar',),
         'subscribe': ('unsubscribe',), 'open': ('close',), 'lock': ('unlock',), 'pin': ('unpin',)}
UPDATE = ('update', 'set', 'edit', 'modify', 'change', 'rename')


def candidates(tool):
    parts, out = tool.split('_'), []
    for i, word in enumerate(parts):
        for swap in PAIRS.get(word.lower(), ()):
            out.append('_'.join(parts[:i] + [swap] + parts[i + 1:]))
    return out


def _schema(meta):
    return (meta or {}).get('inputSchema') or {}


def _fill(schema, effect):
    args, response = effect.get('args_redacted') or {}, effect.get('response') or {}
    required, out = schema.get('required') or [], {}
    for p in schema.get('properties') or {}:
        if p not in required and not p.lower().endswith('id'):
            continue
        if p in args:
            out[p] = '{{args.%s}}' % p
        elif p in response:
            out[p] = '{{response.%s}}' % p
        elif p.lower().endswith('id') and 'id' in response:
            out[p] = '{{response.id}}'
    return out


READS = ('get', 'read', 'fetch', 'describe', 'show', 'view')


def reader(effect, tools):
    """A sibling read of the same object (create_ticket -> get_ticket), filled only from recorded values, or None.
    The planner still requires it to classify as a read before it may run outside the Gate."""
    parts = (effect.get('tool') or '').split('_')
    if len(parts) < 2:
        return None
    for verb in READS:
        name = '_'.join([verb] + parts[1:])
        if name in tools and name != effect.get('tool'):
            schema = _schema(tools[name])
            filled = _fill(schema, effect)
            if filled and all(r in filled for r in schema.get('required') or []):
                return {'tool': name, 'args': filled}
    return None


def infer(effect, tools):
    tool = effect.get('tool') or ''
    check = reader(effect, tools)
    for name in candidates(tool):
        if name in tools:
            schema = _schema(tools[name])
            filled = _fill(schema, effect)
            if filled and all(r in filled for r in schema.get('required') or []):
                return {'tool': name, 'args': filled, 'check': check, 'rationale': f'{name} reverses {tool}'}
    before = effect.get('before') or {}
    if tool.split('_')[0].lower() in UPDATE and tool in tools and before:
        schema = _schema(tools[tool])
        props, args = schema.get('properties') or {}, effect.get('args_redacted') or {}
        filled = {p: '{{before.%s}}' % p for p in props if p in before}
        if filled:
            for p in props:
                if p not in filled and p in args and 'id' in p.lower():
                    filled[p] = '{{args.%s}}' % p
            if all(r in filled for r in schema.get('required') or []):
                return {'tool': tool, 'args': filled, 'check': check, 'rationale': f'{tool} again with the earlier values'}
    return None
