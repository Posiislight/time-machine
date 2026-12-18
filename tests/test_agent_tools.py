import unittest

from scenario_world import World


class AgentToolTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)

    def waiting(self):
        return [e for e in self.w.s.effects(self.w.sid) if e['status'] == 'awaiting_approval']

    def edit(self, title='WRONG'):
        return self.w.do('tracker', 'update_ticket', id='TCK-1', title=title)[0]

    def test_the_tools_are_offered_next_to_the_apps_own(self):
        names = [t['name'] for t in self.w._rpc('tools/list', {}, self.w.agent)[2]['result']['tools']]
        self.assertEqual(names[-3:], ['time_machine_list_actions', 'time_machine_preview_undo', 'time_machine_request_undo'])
        self.assertIn('tracker__update_ticket', names)

    def test_list_says_what_can_be_undone(self):
        edit = self.edit()
        sent, _ = self.w.do('outbox', 'send_email', to='a@example.com', text='hi')
        script, _ = self.w.shell('python3 x.py', lambda r: (r / 'photo.bin').write_bytes(b'x'))
        rows = {r['id']: r for r in self.w.ask('list_actions')[0]['actions']}
        self.assertEqual((rows[edit]['can_undo'], rows[sent]['can_undo'], rows[script]['can_undo']), ('yes', 'no', 'partly'))

    def test_preview_changes_nothing_and_shows_the_values(self):
        e = self.edit()
        seen, calls = self.w.ask('preview_undo', actions=[e])[0], len(self.w.tracker.calls)
        self.assertEqual(list(seen['would_undo'][0]['puts_back'].values()), ['Printer jam'])
        self.assertEqual(self.w.tracker.truth()['TCK-1']['title'], 'WRONG')
        self.assertEqual((len(self.w.tracker.calls), self.waiting()), (calls, []))

    def test_repeating_without_approval_never_runs_and_asks_once(self):
        e = self.edit()
        for _ in range(3):
            self.assertEqual(self.w.ask('request_undo', actions=[e])[0]['state'], 'waiting for approval')
        self.assertEqual(len(self.waiting()), 1)
        self.assertEqual(self.w.tracker.truth()['TCK-1']['title'], 'WRONG')

    def test_declined_stays_declined(self):
        e = self.edit()
        self.w.ask('request_undo', actions=[e])
        self.w.gate.approve(self.w.sid, self.waiting()[0]['id'], 'deny')
        self.assertEqual(self.w.ask('request_undo', actions=[e])[0]['state'], 'declined')
        self.assertEqual((self.waiting(), self.w.tracker.truth()['TCK-1']['title']), ([], 'WRONG'))

    def test_an_approval_covers_only_what_was_shown(self):
        e = self.edit()
        self.w.ask('request_undo', actions=[e])
        self.w.gate.approve(self.w.sid, self.waiting()[0]['id'], 'approve')
        self.edit('LATER')   # a later edit of the same field would now have to be undone too
        self.assertEqual(self.w.ask('request_undo', actions=[e])[0]['state'], 'waiting for approval')
        self.assertEqual(self.w.tracker.truth()['TCK-1']['title'], 'LATER')

    def test_an_approval_is_used_once(self):
        e = self.edit()
        self.w.ask('request_undo', actions=[e])
        self.w.gate.approve(self.w.sid, self.waiting()[0]['id'], 'approve')
        self.w.ask('request_undo', actions=[e])
        again, error = self.w.ask('request_undo', actions=[e])
        self.assertTrue(error)
        self.assertEqual(self.w.tracker.times('update_ticket'), 2)

    def test_an_agent_cannot_reach_another_session_or_its_own_request(self):
        e = self.edit()
        self.w.ask('request_undo', actions=[e])
        ticket = self.waiting()[0]['id']
        self.assertTrue(self.w.ask('request_undo', actions=[ticket])[1])
        other = self.w._rpc('initialize', {})[1]['Mcp-Session-Id']
        result = self.w._rpc('tools/call', {'name': 'time_machine_preview_undo', 'arguments': {'actions': [e]}}, other)[2]['result']
        self.assertTrue(result['isError'])

    def test_bad_arguments_are_explained(self):
        for bad in ({}, {'actions': []}, {'actions': 'x'}, {'actions': [1]}, {'actions': ['nope']}):
            self.assertTrue(self.w.ask('request_undo', **bad)[1], bad)

    def test_a_person_can_still_rewind_everything_after_an_agent_undo(self):
        a, b = self.edit(), self.w.do('catalog', 'updateProduct', productId='prd-1', price=1)[0]
        self.w.ask('request_undo', actions=[a])
        self.w.gate.approve(self.w.sid, self.waiting()[0]['id'], 'approve')
        self.w.ask('request_undo', actions=[a])
        self.assertEqual(self.w.undo()[b], 'Confirmed restored')


if __name__ == '__main__':
    unittest.main()
