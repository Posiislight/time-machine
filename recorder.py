"""Records an outside action's before and after state around the action itself.

begin() reads the before-state and writes the pending effect BEFORE anything is dispatched;
settle() reads again until the world changed, classifies what changed and closes the effect.
"""
import time

import probes


def appended_detail(detail, keys, after):
    """'Set address: side effect, cannot be undone: Email to x: Delivery address changed to Warehouse B'."""
    shown = '; '.join(str(after.get(k)) for k in keys[:3]) + (f' and {len(keys) - 3} more' if len(keys) > 3 else '')
    return f'{detail}: side effect seen ({len(keys)} new entr{"y" if len(keys) == 1 else "ies"}): {shown}'[:500]


class Recorder:
    def __init__(self, sessions, adapters, sleep=time.sleep):
        self.sessions, self.adapters, self.sleep = sessions, adapters, sleep

    def _adapter(self, probe):
        adapter = self.adapters.get(probe['source'])
        if adapter is None:
            raise ValueError('No probe adapter for ' + probe['source'])
        return adapter

    def begin(self, sid, key, kind, description, probe=None, depends_on=None, undo=None, status='pending', meta=None, before=None):
        inverse = None
        if probe:
            adapter = self._adapter(probe)
            if before is None:   # a fresh observed value may stand in for this read (gate.py)
                before = probes.check_size(adapter.read(probe.get('target')))   # a failed read dispatches nothing
            if probes.tier(probe['source']) == 'service':
                inverse = 'restore'
        if undo:
            inverse = 'recipe'
        return self.sessions.effect(sid, key, kind, status, description, undo, probe, before, depends_on, inverse, meta=meta)

    def _effect(self, sid, eid):
        effect = self.sessions.get_effect(sid, eid)
        if not effect:
            raise ValueError('Action not found')
        return effect

    def _settled(self, sid, eid, adapter, probe, before, after, wait, reads=8):
        for _ in range(reads):
            self.sleep(wait)
            try:
                again = probes.check_size(adapter.read(probe.get('target')))
            except Exception as error:   # keep what was seen; the undo compares with the store again before it writes
                self.sessions.record(sid, 'settle_failed', {'id': eid, 'error': str(error)})
                break
            if again == after:
                break
            after = again
        return after, probes.changed_keys(before, after)

    def settle(self, sid, eid, attempts=3, wait=2.0):
        effect = self._effect(sid, eid)
        probe = effect.get('probe')
        if not probe:
            raise ValueError('This action has no probe')
        if effect['status'] not in ('pending', 'unknown'):
            raise ValueError('Only unresolved actions can be settled')
        adapter, source = self._adapter(probe), probe['source']
        before = effect.get('before') or {}
        after, changed = {}, []
        for i in range(attempts):
            if i:
                self.sleep(wait)
            try:
                after = probes.check_size(adapter.read(probe.get('target')))
            except Exception as error:
                self.sessions.record(sid, 'settle_failed', {'id': eid, 'error': str(error)})
                if i < attempts - 1:   # one throttled or dropped read is not the end: look again
                    continue
                raise
            changed = probes.changed_keys(before, after)
            if changed:
                if attempts > 1:   # one save can reach the store in parts (a name, then its price): read until it stops changing
                    after, changed = self._settled(sid, eid, adapter, probe, before, after, wait)
                break
        if not changed:
            if effect['status'] == 'pending':
                self.sessions.mark_unknown(sid, eid, f'No change seen by {source} after {attempts} reads')
            return self._effect(sid, eid)
        roles = {k: adapter.role(k, before.get(k), after.get(k)) for k in changed}
        appended = [k for k in changed if roles[k] == 'append_only']
        rest = [k for k in changed if roles[k] != 'append_only']
        if appended and rest and effect['kind'] not in ('message', 'payment'):
            child = self.sessions.effect(sid, effect['operation_key'] + ':appended', adapter.appended_kind(appended), 'completed',
                                         appended_detail(effect['detail'], appended, after), None, probe,
                                         {k: before[k] for k in appended if k in before}, [effect['operation_key']], None)
            self.sessions.observe(sid, child, after, {k: roles[k] for k in appended})
            changed = rest
        inverse = None
        if effect.get('inverse') == 'restore' and adapter.reversibility(before, after) == 'conditional':
            inverse = 'restore_conditional'
        self.sessions.observe(sid, eid, after, {k: roles[k] for k in changed}, inverse)
        self.sessions.reconcile(sid, eid, 'completed', probes.observed(source, changed, before, after))
        return self._effect(sid, eid)

    def settle_object(self, sid, eid, failed=False):
        """After a call to a connected app: read the object again and store what changed and the way back.

        Returns False when the probe can't speak for the call. The probe is then dropped, so nothing is claimed from it."""
        effect = self._effect(sid, eid)
        adapter, seen = self._adapter(effect['probe']), None
        for attempt in range(2):
            try:
                seen = adapter.settled(effect, failed)
                if seen:
                    probes.check_size(seen['after'])
                break
            except Exception as error:
                seen = None
                self.sessions.record(sid, 'settle_failed', {'id': eid, 'error': str(error)})
                if attempt == 0:
                    self.sleep(0.5)
        if not seen:
            self.release(sid, eid)
            return False
        if 'before' in seen:   # a probe that only learns afterwards which things to describe
            self.sessions.annotate(sid, eid, before=seen['before'])
        self.sessions.annotate(sid, eid, probe={'source': effect['source'], 'target': seen['target']}, inverse=seen['inverse'])
        self.sessions.observe(sid, eid, seen['after'], seen['changed'])
        return True

    def release(self, sid, eid):
        self.sessions.annotate(sid, eid, probe=None, source=None, before=None, inverse=None)

    def reconcile(self, sid, eid, status, evidence):
        effect = self._effect(sid, eid)
        probe = effect.get('probe')
        if probe and status == 'completed' and effect['status'] in ('pending', 'unknown'):
            adapter = self._adapter(probe)
            before = effect.get('before') or {}
            after = probes.check_size(adapter.read(probe.get('target')))
            changed = probes.changed_keys(before, after)
            self.sessions.observe(sid, eid, after, {k: adapter.role(k, before.get(k), after.get(k)) for k in changed})
        self.sessions.reconcile(sid, eid, status, evidence)
