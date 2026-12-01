import tempfile
import unittest

import actions
from control import Control
from core import Store
from gate import Gate
from sessions import Sessions


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.control = Control(self.store)
        self.sid = self.sessions.create('x', {'agent': {'recovery': 'logical', 'state': {}}})

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_default_is_running(self):
        self.assertEqual(self.control.get(self.sid), {'state': 'running', 'pause_after_step': False, 'abort': False})
        self.assertTrue(self.control.allows(self.sid))

    def test_pause_resume_stop(self):
        self.control.set(self.sid, 'paused')
        self.assertFalse(self.control.allows(self.sid))
        self.control.set(self.sid, 'running')
        self.assertTrue(self.control.allows(self.sid))
        self.control.set(self.sid, 'stopped')
        self.assertFalse(self.control.allows(self.sid))

    def test_bad_state_and_flag_rejected(self):
        with self.assertRaises(ValueError):
            self.control.set(self.sid, 'bogus')
        with self.assertRaises(ValueError):
            self.control.flag(self.sid, 'bogus')

    def test_gate_refuses_writes_when_paused_but_allows_reads_and_recovery(self):
        gate = Gate(self.sessions, {}, {}, None, 30, control=self.control)
        self.control.set(self.sid, 'paused')
        base = actions.normalize('mcp', 's', 't', {'n': 't'})
        write = {**base, 'category': 'update', 'confidence': 'native', 'resources': [], 'pattern_id': None}
        out = gate.begin(self.sid, write)
        self.assertEqual(out['decision'], 'refuse')
        self.assertIn('paused', out['reason'])
        self.assertEqual(gate.begin(self.sid, {**write, 'category': 'read'})['decision'], 'allow')
        recovery = gate.begin(self.sid, {**write, 'channel': 'recovery'})
        self.assertNotEqual(recovery.get('reason', ''), 'Session is paused')


if __name__ == '__main__':
    unittest.main()
