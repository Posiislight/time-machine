import tempfile
import unittest

from branches import Branches
from core import Store
from sessions import Sessions

RES = {'agent': {'recovery': 'logical', 'state': {}}}


class BranchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.branches = Branches(self.store, self.sessions)
        self.sid = self.sessions.create('Shop', RES)
        for i in (1, 2):
            self.add(i)
        self.cp = self.sessions.checkpoint(self.sid, 'C1')
        for i in (3, 4):
            self.add(i)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def add(self, i):
        return self.sessions.effect(self.sid, f'k{i}', 'external', 'completed', f'step {i}')

    def test_create_validates(self):
        out = self.branches.create(self.sid, 'fix-qty', self.cp)
        self.assertEqual(out['status'], 'draft')
        with self.assertRaises(ValueError):
            self.branches.create(self.sid, 'fix-qty', self.cp)
        for bad in ('Main', 'main', 'a b', '', 'x' * 41):
            with self.assertRaises(ValueError):
                self.branches.create(self.sid, bad, self.cp)
        with self.assertRaises(ValueError):
            self.branches.create(self.sid, 'ok', 'nope')

    def test_list_has_main_first_and_ordinals_count(self):
        self.branches.create(self.sid, 'one', self.cp)
        self.assertEqual(self.branches.list(self.sid)[0]['name'], 'main')
        second = self.sessions.checkpoint(self.sid, 'C2')
        marks = self.branches.checkpoints(self.sid)
        self.assertEqual([m['ordinal'] for m in marks], [1, 2])
        self.assertEqual([m['id'] for m in marks][-1], second)
        self.assertEqual(marks[0]['position'], 2)

    def test_compare_attributes_new_effects_to_the_active_branch(self):
        self.branches.create(self.sid, 'fix-qty', self.cp)
        self.branches.activate(self.sid, 'fix-qty')
        self.add(5)
        self.add(6)
        self.assertEqual(self.branches.assign_new_effects(self.sid), 2)
        out = self.branches.compare(self.sid, 'main', 'fix-qty')
        self.assertEqual(len(out['only_b']), 2)
        self.assertEqual(len(out['only_a']), 2)
        self.assertEqual(out['a']['actions'], 4)
        self.assertEqual(out['b']['actions'], 4)
        effects = self.sessions.effects(self.sid)
        self.assertEqual(out['only_b'], [effects[4]['id'], effects[5]['id']])
        shared = {effects[0]['id'], effects[1]['id']}
        self.assertFalse(shared & (set(out['only_a']) | set(out['only_b'])))

    def test_ordinals_restart_for_each_session_and_status_can_be_set(self):
        other = self.sessions.create('Other', RES)
        self.sessions.effect(other, 'z1', 'external', 'completed', 'only one')
        self.sessions.checkpoint(other, 'first')
        self.assertEqual([c['ordinal'] for c in self.branches.checkpoints(other)], [1])
        self.assertEqual(self.branches.checkpoints(other)[0]['position'], 1)
        self.branches.create(self.sid, 'old', self.cp)
        self.branches.set_status(self.sid, 'old', 'historical')
        self.assertEqual(self.branches.list(self.sid)[1]['status'], 'historical')
        with self.assertRaises(ValueError):
            self.branches.set_status(self.sid, 'old', 'bogus')
        with self.assertRaises(ValueError):
            self.branches.set_status(self.sid, 'ghost', 'draft')

    def test_activate_main_and_unknown(self):
        self.branches.activate(self.sid, 'main')
        with self.assertRaises(ValueError):
            self.branches.activate(self.sid, 'ghost')
        with self.assertRaises(ValueError):
            self.branches.compare(self.sid, 'main', 'ghost')


if __name__ == '__main__':
    unittest.main()
