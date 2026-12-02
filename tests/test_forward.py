"""Roll forward: undone actions are put back from their recorded after-state, checked before and after."""
import tempfile
import unittest

import outcomes
import undo
from core import Store
from fakes import FakeProbe
from forward import Forward
from recorder import Recorder
from sessions import Sessions

PROBE = {'source': 'store', 'target': {}}


class ForwardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.sessions = Sessions(Store(self.temp.name))
        self.sid = self.sessions.create('Forward', {'agent': {'recovery': 'logical', 'state': {}}})
        self.probe = FakeProbe(world={'store:cart:item:paper:qty': 10, 'store:cart:shipping': 'Standard', 'store:cart:address': 'HQ',
                                      'store:cart:total': 454.65}, roles={'store:cart:total': 'derived'})
        self.recorder = Recorder(self.sessions, {'store': self.probe}, sleep=lambda s: None)
        self.undo = undo.Undo(self.sessions, {'store': self.probe}, lambda recipe: None)
        self.forward = Forward(self.sessions, {'store': self.probe})

    def tearDown(self):
        self.temp.cleanup()

    def record(self, key, change):
        eid = self.recorder.begin(self.sid, key, 'change', 'Changed ' + key, probe=PROBE)
        self.probe.world.update(change)
        self.recorder.settle(self.sid, eid)
        return eid

    def undo_all(self, *eids):
        effects = {e['id']: e for e in self.sessions.effects(self.sid)}
        for eid in eids:
            self.assertIsNone(self.undo.reverse_one(self.sid, effects[eid]))
            effects = {e['id']: e for e in self.sessions.effects(self.sid)}

    def status(self, eid):
        return next(e['status'] for e in self.sessions.effects(self.sid) if e['id'] == eid)

    def go(self, checkpoint=None, effects=None):
        plan = self.forward.plan(self.sid, checkpoint, effects)
        return self.forward.run(self.sid, plan['receipt'], checkpoint, effects)

    def test_puts_undone_actions_back_and_checks_them(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        ship = self.record('ship', {'store:cart:shipping': 'Next-day'})
        self.undo_all(ship, qty)
        self.assertEqual(self.probe.world['store:cart:shipping'], 'Standard')
        out = self.go()
        self.assertEqual([r['state'] for r in out['steps']], [outcomes.CONFIRMED, outcomes.CONFIRMED])
        self.assertEqual(out['state'], outcomes.CONFIRMED)
        self.assertEqual((self.status(qty), self.status(ship)), ('completed', 'completed'))
        self.assertEqual((self.probe.world['store:cart:item:paper:qty'], self.probe.world['store:cart:shipping']), (100, 'Next-day'))
        kinds = [e['kind'] for e in self.sessions.state(self.sid)['events']]
        self.assertIn('forward_started', kinds)
        self.assertEqual(kinds.count('redone'), 2)
        self.assertEqual(kinds[-1], 'forward_run')

    def test_runs_oldest_first(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        ship = self.record('ship', {'store:cart:shipping': 'Next-day'})
        self.undo_all(ship, qty)
        self.assertEqual([s['effect'] for s in self.forward.plan(self.sid)['steps']], [qty, ship])

    def test_forward_to_a_checkpoint_only_puts_back_what_came_before_it(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        cp = self.sessions.checkpoint(self.sid, 'After paper')
        ship = self.record('ship', {'store:cart:shipping': 'Next-day'})
        self.undo_all(ship, qty)
        out = self.go(checkpoint=cp)
        self.assertEqual([r['effect'] for r in out['steps']], [qty])
        self.assertEqual((self.status(qty), self.status(ship)), ('completed', 'undone'))

    def test_an_earlier_action_on_the_same_value_comes_along(self):
        first = self.record('first', {'store:cart:item:paper:qty': 100})
        second = self.record('second', {'store:cart:item:paper:qty': 200})
        self.undo_all(second, first)
        self.assertEqual([s['effect'] for s in self.forward.plan(self.sid, effects=[second])['steps']], [first, second])
        self.go(effects=[second])
        self.assertEqual(self.probe.world['store:cart:item:paper:qty'], 200)

    def test_a_change_since_the_rollback_blocks_the_plan(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        self.probe.world['store:cart:item:paper:qty'] = 7   # someone changed it after the rollback
        plan = self.forward.plan(self.sid)
        self.assertTrue(plan['blocked'])
        self.assertIn('changed since the rollback', plan['reasons'][0])
        with self.assertRaises(ValueError):
            self.forward.run(self.sid, plan['receipt'])
        self.assertEqual(self.status(qty), 'undone')

    def test_a_value_already_put_back_by_someone_else_is_fine(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        self.probe.world['store:cart:item:paper:qty'] = 100   # already what roll forward would write
        plan = self.forward.plan(self.sid)
        self.assertFalse(plan['blocked'])
        out = self.forward.run(self.sid, plan['receipt'])
        self.assertEqual((out['state'], self.status(qty)), (outcomes.CONFIRMED, 'completed'))

    def test_a_change_during_the_run_is_a_conflict_and_touches_nothing(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        plan = self.forward.plan(self.sid)
        self.probe.world['store:cart:item:paper:qty'] = 7
        self.forward.plan = lambda *a, **k: plan   # the receipt was read before the change
        out = self.forward.run(self.sid, plan['receipt'])
        self.assertEqual(out['steps'][0]['state'], outcomes.CONFLICT)
        self.assertEqual(self.probe.world['store:cart:item:paper:qty'], 7)
        self.assertEqual(self.status(qty), 'undone')

    def test_a_read_back_that_does_not_match_fails(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        self.probe.restore = lambda target, values, current: None   # the app accepted the call but changed nothing
        out = self.go()
        self.assertEqual(out['steps'][0]['state'], outcomes.FAILED)
        self.assertEqual(self.status(qty), 'undone')

    def test_actions_it_cannot_write_are_left_for_the_agent(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        plan = Forward(self.sessions, {}).plan(self.sid)
        self.assertEqual(plan['steps'][0]['source'], 'unsupported')
        self.assertIn('Ask the agent', plan['steps'][0]['note'])
        with self.assertRaises(ValueError):
            Forward(self.sessions, {}).run(self.sid, plan['receipt'])

    def test_nothing_to_roll_forward(self):
        self.record('qty', {'store:cart:item:paper:qty': 100})
        with self.assertRaises(ValueError):
            self.forward.plan(self.sid)
        with self.assertRaises(ValueError):
            self.forward.plan(self.sid, effects=['missing'])

    def test_a_put_back_action_can_be_rolled_back_again(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        self.go()
        self.undo_all(qty)
        self.assertEqual((self.status(qty), self.probe.world['store:cart:item:paper:qty']), ('undone', 10))

    def test_demo_sessions_are_simulated(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.undo_all(qty)
        self.probe.world['store:cart:item:paper:qty'] = 10
        sim = Forward(self.sessions, {}, is_demo=lambda sid: True)
        plan = sim.plan(self.sid)
        self.assertEqual(plan['steps'][0]['source'], 'demo')
        out = sim.run(self.sid, plan['receipt'])
        self.assertEqual((out['state'], out['demo'], self.status(qty)), (outcomes.CONFIRMED, True, 'completed'))
        self.assertEqual(self.probe.world['store:cart:item:paper:qty'], 10)   # nothing outside was touched


if __name__ == '__main__':
    unittest.main()
