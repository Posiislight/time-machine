import json
import tempfile
import unittest

import undo
from control import Control
from core import Store
from executor import Executor
from fakes import FakeProbe
from gate import Gate
from planner import Planner
from recorder import Recorder
from sessions import Sessions

RES = {'agent': {'recovery': 'logical', 'state': {}}}


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.s = Sessions(self.store)
        self.control = Control(self.store)
        self.sid = self.s.create('Run', RES)
        self.probe = FakeProbe(world={'store:a': 1})
        adapters = {'store': self.probe}
        self.recorder = Recorder(self.s, adapters, sleep=lambda s: None)
        gate = Gate(self.s, adapters)
        self.planner = Planner(self.s, adapters, tools=lambda server: {})
        self.ex = Executor(self.s, gate, self.planner, undo.Undo(self.s, adapters, lambda r: None), {}, control=self.control)
        self.effects = [self.probed(2), self.probed(3)]

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def probed(self, value):
        eid = self.recorder.begin(self.sid, f'a{value}', 'change', f'Set a to {value}', probe={'source': 'store', 'target': {}})
        self.probe.world['store:a'] = value
        self.recorder.settle(self.sid, eid)
        return eid

    def run_plan(self):
        plan = self.planner.plan(self.sid, effects=self.effects)
        return self.ex.run(self.sid, plan['receipt'], [], effects=self.effects)

    def events(self, kind):
        return [json.loads(e['detail']) for e in self.s.state(self.sid)['events'] if e['kind'] == kind]

    def test_emits_started_and_step_events(self):
        out = self.run_plan()
        self.assertIsNone(out['interrupted'])
        self.assertEqual(self.events('recovery_started'), [{'total': 2, 'checkpoint': None}])
        steps = self.events('recovery_step')
        self.assertEqual([s['state'] for s in steps][::2], ['running', 'running'])
        self.assertEqual(len(steps), 4)
        self.assertNotIn(steps[1]['state'], ('running',))
        self.assertEqual(steps[0]['step'], steps[1]['step'])

    def test_pause_after_step_stops_after_first_step(self):
        self.control.flag(self.sid, 'pause_after_step')
        out = self.run_plan()
        self.assertEqual(out['interrupted'], 'paused')
        self.assertEqual(len(out['steps']), 1)
        self.assertTrue(out['remaining'])
        self.assertFalse(self.control.get(self.sid)['pause_after_step'])
        self.assertEqual(len(self.events('recovery_paused')), 1)

    def test_abort_flag_stops_before_next_step(self):
        self.control.flag(self.sid, 'abort')
        out = self.run_plan()
        self.assertEqual(out['interrupted'], 'aborted')
        self.assertEqual(out['steps'], [])
        self.assertFalse(self.control.get(self.sid)['abort'])
        self.assertEqual(len(self.events('recovery_aborted')), 1)


if __name__ == '__main__':
    unittest.main()
