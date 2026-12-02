"""Policy: decide before a call runs. Pure: no I/O. Execution plane."""
import math

DEFAULTS = {'hold_seconds': 20, 'max_sends': 20, 'max_deletes': 50, 'spend_cap': None}
DUPLICATE_SENSITIVE = ('send', 'financial', 'publish', 'unknown')
HAPPENED = ('completed', 'pending', 'unknown', 'held')
RECOVERY_REFUSED = ('send', 'financial', 'publish')


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def decide(action, effects, settings=None, approved=False):
    s = {**DEFAULTS, **(settings or {})}
    category = action['category']
    if category == 'read':
        return {'decision': 'allow', 'flag': False}
    if action.get('channel') == 'recovery':
        if category in RECOVERY_REFUSED:
            return {'decision': 'refuse', 'reason': 'A recovery step may not send a message, publish or move money'}
        if any(e.get('args_hash') == action['args_hash'] and e['status'] in HAPPENED for e in effects):
            # approval never covers this: a "reversal" identical to a call that already ran is that call again
            return {'decision': 'refuse', 'reason': 'A recovery step may not repeat an action that already happened'}
    reasons = []
    resources = set(action.get('resources') or [])
    if resources and any(e['status'] in ('pending', 'unknown') and resources & set(e.get('resources') or [])
                         for e in effects):
        reasons.append('An earlier action on the same resource has an uncertain outcome')
    if category in DUPLICATE_SENSITIVE and any(
            e.get('args_hash') == action['args_hash'] and e['status'] in HAPPENED
            and e.get('category') in DUPLICATE_SENSITIVE for e in effects):
        reasons.append('This exact action already happened')
    if category == 'financial':
        cap, amount = s['spend_cap'], _number(action['args'].get('amount'))
        if cap is not None and amount is not None:
            spent = sum(_number((e.get('args_redacted') or {}).get('amount')) or 0 for e in effects
                        if e.get('category') == 'financial' and e['status'] in HAPPENED)
            if spent + amount > cap:
                return {'decision': 'refuse', 'reason': f'This would pass the spend cap of {cap} for this session'}
        note = " The spend cap can't be checked: no amount was given." if cap is not None and amount is None else ''
        reasons.append('Payments always need approval.' + note)
    counted = {'send': ('max_sends', 'Send'), 'delete': ('max_deletes', 'Delete')}
    if category in counted:
        limit, label = counted[category]
        done = sum(1 for e in effects if e.get('category') == category and e['status'] in HAPPENED)
        if done >= s[limit]:
            reasons.append(f'{label} limit of {s[limit]} for this session reached')
    if reasons and not approved:
        return {'decision': 'require_approval', 'reason': ' '.join(reasons)}
    if category == 'send':
        return {'decision': 'stage', 'seconds': s['hold_seconds']}
    first = category == 'unknown' and not any(
        e.get('server') == action['server'] and e.get('tool') == action['tool'] for e in effects)
    return {'decision': 'allow', 'flag': first}
