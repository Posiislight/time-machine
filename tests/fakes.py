"""Test-only probe fake: an in-memory world behind the ProbeAdapter interface."""
import probes


class FakeProbe(probes.ProbeAdapter):
    def __init__(self, source='store', world=None, roles=None, conditional=False, fail_reads=0):
        self.source = source
        self.world = {} if world is None else world
        self.roles = roles or {}
        self.conditional = conditional
        self.fail_reads = fail_reads
        self.reads = 0

    def read(self, target):
        self.reads += 1
        if self.fail_reads > 0:
            self.fail_reads -= 1
            raise OSError('fake read failure')
        prefix = (target or {}).get('prefix', '')
        return dict((k, v) for k, v in self.world.items() if k.startswith(prefix))

    def restore(self, target, before, current):
        self.world.update(before)
        return {'restored': sorted(before)}

    def reversibility(self, before, after):
        return 'conditional' if self.conditional else 'reversible'

    def role(self, key, before_value, after_value):
        hits = [p for p in self.roles if key.startswith(p)]
        return self.roles[max(hits, key=len)] if hits else 'state'

    def appended_kind(self, keys=None):
        return 'message'
