import tempfile
import unittest

import demo
import undo
from branches import Branches
from compensations import Compensations
from core import Store
from sessions import Sessions
from uiapi import UiApi


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.branches = Branches(self.store, self.sessions)
        self.comp = Compensations(self.store, self.sessions)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def scenario(self, sid):
        return next(s for s in demo.load() if s['id'] == sid)

    def test_load_returns_four_unique_scenarios_with_the_documented_fields(self):
        found = demo.load()
        self.assertEqual(len(found), 4)
        self.assertEqual(len({s['id'] for s in found}), 4)
        for s in found:
            for field in ('id', 'title', 'subtitle', 'steps', 'reversibility', 'minutes', 'timeline', 'effects', 'checkpoints', 'branches'):
                self.assertIn(field, s)

    def test_play_creates_a_session_with_the_fixture_effects_and_checkpoints(self):
        for scenario in demo.load():
            sid = demo.play(self.sessions, self.branches, scenario['id'], self.comp)
            state = self.sessions.state(sid)
            self.assertEqual(state['document']['title'], '[Simulated] ' + scenario['title'])
            self.assertEqual(state['document']['resources'], {'agent': {'recovery': 'logical', 'state': {'demo': True}}})
            self.assertEqual(len(state['effects']), len(scenario['effects']))
            self.assertEqual([c['label'] for c in state['checkpoints']], [c['label'] for c in scenario['checkpoints']])
            self.assertEqual({b['name'] for b in self.branches.list(sid)} - {'main'}, {b['name'] for b in scenario['branches']})

    def test_shopping_reproduces_the_designed_history(self):
        sid = demo.play(self.sessions, self.branches, 'shopping')
        effects = self.sessions.effects(sid)
        self.assertEqual(len(effects), 12)
        self.assertEqual(effects[6]['detail'], 'Change paper quantity 10 → 100')
        self.assertEqual(effects[6]['tool'], 'cart.update')
        self.assertEqual(effects[6]['before']['Paper qty'], '10')
        self.assertEqual(effects[6]['after']['Paper qty'], '100')
        self.assertEqual([undo.classify(e) for e in effects][:3], ['read-only', 'read-only', 'reversible'])
        self.assertEqual(undo.classify(effects[7]), 'conditional')
        self.assertEqual(effects[9]['status'], 'not_completed')
        self.assertEqual(undo.classify(effects[11]), 'not-run')   # waiting for approval: it never ran
        self.assertEqual([f"C{c['ordinal']}@{c['position']}" for c in self.branches.checkpoints(sid)], ['C1@3', 'C2@5', 'C3@9'])
        names = {b['name']: b['status'] for b in self.branches.list(sid)}
        self.assertEqual((names['fix-paper-qty'], names['attempt-1']), ('draft', 'historical'))

    def test_shopping_paper_quantity_has_two_dependents(self):
        sid = demo.play(self.sessions, self.branches, 'shopping')
        effects = self.sessions.effects(sid)
        later = {b for a, b in undo.edges(effects) if a == effects[6]['id']}
        self.assertEqual(later, {effects[8]['id'], effects[10]['id']})
        self.assertIn(effects[2]['id'], {a for a, b in undo.edges(effects) if b == effects[6]['id']})

    def test_irreversible_scenario_has_a_compensation_proposal(self):
        sid = demo.play(self.sessions, self.branches, 'irreversible', self.comp)
        effects = self.sessions.effects(sid)
        proposals = self.comp.for_effect(sid, effects[4]['id'])
        self.assertEqual([p['status'] for p in proposals], ['proposed'])
        self.assertEqual(undo.classify(effects[2]), 'irreversible')

    def test_playing_twice_creates_two_sessions(self):
        a = demo.play(self.sessions, self.branches, 'shopping')
        b = demo.play(self.sessions, self.branches, 'shopping')
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.sessions.list()), 2)

    def test_unknown_id_raises(self):
        with self.assertRaises(ValueError):
            demo.play(self.sessions, self.branches, 'nope')

    def test_ui_api_lists_and_plays_scenarios(self):
        rt = {'sessions': self.sessions, 'branches': self.branches, 'compensations': self.comp}
        ui = UiApi(rt)
        listed = ui.demo_scenarios()['scenarios']
        self.assertEqual([s['id'] for s in listed], ['workplace', 'irreversible', 'conflict'])
        self.assertNotIn('effects', listed[0])
        out = ui.demo_play('shopping')
        self.assertEqual(len(self.sessions.effects(out['id'])), 12)
        with self.assertRaises(ValueError):
            ui.demo_play('nope')


if __name__ == '__main__':
    unittest.main()
