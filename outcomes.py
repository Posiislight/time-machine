"""The eight recovery outcome states, computed from stored data only."""
CONFIRMED = 'Confirmed restored'
REPORTED = 'Reported successful'
PARTIAL = 'Partially restored'
CONFLICT = 'Conflict detected'
FAILED = 'Failed'
UNCERTAIN = 'Uncertain'
IRREVERSIBLE = 'Irreversible'
UNSUPPORTED = 'Unsupported'
RESTORED = (CONFIRMED, REPORTED)
SEVERITY = (FAILED, CONFLICT, UNCERTAIN, PARTIAL, UNSUPPORTED, IRREVERSIBLE, REPORTED, CONFIRMED)


def from_check(result, tier, compared):
    if result == 'match' and compared > 0:
        return CONFIRMED if tier == 'service' else REPORTED
    if result == 'drift':
        return CONFLICT
    if result == 'mismatch':
        return FAILED
    return UNCERTAIN


def run_state(states, not_run=0):
    if not states:
        return None
    restored = [s for s in states if s in RESTORED]
    if restored and (not_run or len(restored) < len(states)):
        return PARTIAL
    return min(states, key=SEVERITY.index)
