"""The dashboard never presents more than the backend verified: simulated sessions, banner text, titles, statuses."""
import unittest

import demo
import outcomes
import uiapi
from test_ui_recovery import Base


class SimulatedSessionTests(Base):
    def test_scripted_checks_are_stored_and_shown_as_simulated(self):
        sid = self.play('shopping')
        state = self.sessions.state(sid)
        self.assertTrue(state['verifications'])
        self.assertEqual({v['tier'] for v in state['verifications']}, {demo.TIER})
        session = self.ui.session(sid)
        self.assertTrue(session['simulated'])
        self.assertEqual(session['status'], 'simulated')   # never 'running': no agent runs in a script
        row = next(r for r in self.ui.sessions()['sessions'] if r['id'] == sid)
        self.assertEqual((row['simulated'], row['kind'], row['status']), (True, 'simulated', 'simulated'))
        action = self.ui.action(sid, state['effects'][6]['id'])
        self.assertTrue(action['simulated'])
        self.assertTrue(all(v['tier'] == demo.TIER for v in action['evidence']))

    def test_the_shopping_cards_rewind_to_C2_succeeds_and_is_labelled_simulated(self):
        sid = self.play('shopping')
        out = self.run_recovery(sid, checkpoint=self.checkpoint(sid, 2))
        report = out['report']
        self.assertIn(report['state'], outcomes.RESTORED)   # the removed chair is conditional, so 'Reported successful'
        self.assertEqual(report['failed'], [])
        self.assertTrue(report['simulated'])
        self.assertEqual({r['source'] for r in report['rows']}, {'SIM'})
        self.assertTrue(report['headline'].startswith('Simulated restore of C2'), report['headline'])
        for ev in report['evidence']:
            self.assertTrue(ev['text'].startswith('Simulated'), ev['text'])
            self.assertNotIn('Confirmed by', ev['text'])
        statuses = {e['detail']: e['status'] for e in self.sessions.effects(sid)}
        self.assertEqual(statuses['Change paper quantity 10 → 100'], 'undone')   # the actual mistake is undone
        text = report['outcome']['text']
        self.assertNotIn('checked in the store', text)
        self.assertIn('(simulated)', text)

    def test_older_confirmed_by_wording_is_rewritten_for_simulated_sessions(self):
        self.assertEqual(demo.honest_text('Confirmed by Google Sheets: 2 of 2 values match'),
                         'Simulated: 2 of 2 values match (Google Sheets was not contacted)')
        self.assertTrue(demo.honest_text('Reversed').startswith('Simulated'))


class SimulatorParityTests(Base):
    def test_a_refused_step_holds_back_only_what_it_depends_on(self):
        sid = self.play('conflict')
        out = self.run_recovery(sid, checkpoint=self.checkpoint(sid, 2))
        statuses = {e['detail']: e['status'] for e in self.sessions.effects(sid)}
        self.assertEqual(statuses['Set delivery address to Warehouse B'], 'completed')   # refused (scripted 409)
        self.assertEqual(statuses['Change paper quantity 10 → 100'], 'undone')          # independent, so still undone
        self.assertEqual(out['result']['remaining'], [])
        self.assertEqual(out['report']['state'], outcomes.PARTIAL)


class OutcomeBannerTests(Base):
    def test_each_field_appears_once_with_its_final_value_and_no_blanks(self):
        sid = self.play('shopping')
        out = self.run_recovery(sid, checkpoint=self.checkpoint(sid, 2))
        text = out['report']['outcome']['text']
        self.assertNotIn('back to —', text)
        self.assertEqual(text.count('Cart total'), 1, text)
        self.assertIn('Paper qty is back to 10', text)


class RealRewindRecordTests(Base):
    """Shaped like the real S1 rewind: the executor records its own inverse calls as effects (channel 'recovery'), and
    the report is opened later, after a restart, with no recovery job in memory."""

    def setUp(self):
        super().setUp()
        s, sid = self.sessions, self.sessions.create('Live', {})
        self.sid = sid
        s.record(sid, 'session_autorun_started', {})
        cp = s.checkpoint(sid, 'Before the task')
        self.cp = cp if isinstance(cp, str) else cp['id']
        changes = []
        for i, (key, was, now) in enumerate((('store:cart:item:pens:qty', 5, 12), ('store:cart:address', 'HQ', 'Warehouse B'))):
            eid = s.effect(sid, f'a{i}', 'change', 'completed', f'so I click Update {i}', probe={'source': 'store'}, before={key: was},
                           inverse='restore', meta={'channel': 'autorun', 'tool': 'computer.left_click'})
            s.observe(sid, eid, {key: now}, {key: 'state'}, 'restore')
            changes.append(eid)
        s.effect(sid, 'a1:appended', 'message', 'completed', 'Set address: side effect seen (1 new entry): Email to procurement@acme.example',
                 meta={'channel': 'autorun', 'category': 'send'})
        s.record(sid, 'session_autorun_ended', {'state': 'completed', 'reason': 'done'})
        s.record(sid, 'recovery_started', {'total': 2, 'checkpoint': self.cp})
        steps = []
        for n, eid in enumerate(reversed(changes)):
            s.effect(sid, f'r{n}', 'change', 'completed', 'restore on store.test', meta={'channel': 'recovery', 'tool': 'restore'})
            s.mark_undone(sid, eid, 'Confirmed by Northwind Supply: 1 of 1 values match')
            s.record(sid, 'recovery_step', {'step': f'{eid}:{n}', 'effect': eid, 'state': 'Confirmed restored', 'seconds': 1})
            steps.append([f'{eid}:{n}', 'Confirmed restored'])
        s.record(sid, 'recovery_run', {'state': 'Partially restored', 'steps': steps, 'remaining': [], 'held_back': []})
        s.record(sid, 'rewound', {'checkpoint': self.cp})

    def test_the_recoverys_own_calls_are_recovery_steps_not_irreversible_agent_actions(self):
        rows = self.ui.session(self.sid)['effects']
        own = [r for r in rows if r['title'].startswith('Recovery step')]
        self.assertEqual(len(own), 2)
        self.assertEqual({r['reversibility'] for r in own}, {'recovery'})

    def test_one_checkpoint_rewind_is_one_move_on_the_timeline(self):
        rewinds = self.ui.session(self.sid)['rewinds']
        self.assertEqual(len(rewinds), 1, rewinds)
        self.assertEqual(rewinds[0]['checkpoint_id'], self.cp)
        self.assertEqual(len(rewinds[0]['steps']), 2)

    def test_a_selective_rewind_does_not_say_restored_to_the_actions(self):
        s = self.sessions
        sid = s.create('Live', {})
        eid = s.effect(sid, 'a', 'change', 'completed', 'x', probe={'source': 'store'}, before={'store:cart:address': 'HQ'}, inverse='restore')
        s.record(sid, 'recovery_started', {'total': 1})
        s.record(sid, 'recovery_step', {'step': f'{eid}:0', 'effect': eid, 'state': 'Confirmed restored', 'seconds': 1})
        s.record(sid, 'recovery_run', {'state': 'Confirmed restored', 'steps': [[f'{eid}:0', 'Confirmed restored']], 'remaining': [], 'held_back': []})
        self.ui._jobs.clear()
        report = self.ui.recovery_result(sid)['report']
        self.assertNotIn('Restored to the', report['headline'])

    def test_a_report_opened_later_names_the_checkpoint_and_the_kept_email(self):
        report = self.ui.recovery_result(self.sid)['report']
        self.assertTrue(report['only_kept'])
        self.assertEqual(report['headline'], 'Restored to C1, except 1 irreversible action that stays')
        self.assertIn('Email to procurement', report['kept'][0]['detail'])

    def test_after_the_rewind_the_position_ignores_the_recoverys_own_calls(self):
        position = self.ui.session(self.sid)['position']
        self.assertEqual(position['seq'], 3)   # the kept email is the last step still in effect
        self.assertTrue(position['title'].startswith('Side effect'))

    def test_partial_only_because_of_the_kept_email_does_not_ask_for_review(self):
        status = next(r for r in self.ui.sessions()['sessions'] if r['id'] == self.sid)['status']
        self.assertNotEqual(status, 'awaiting review')


class StatusTests(Base):
    def live(self):
        sid = self.sessions.create('Live', {})
        self.sessions.record(sid, 'session_autorun_started', {})
        return sid

    def status(self, sid):
        return next(r for r in self.ui.sessions()['sessions'] if r['id'] == sid)['status']

    def test_ended_auto_runs_say_how_they_ended(self):
        for state, label in (('completed', 'finished'), ('incomplete', 'incomplete'), ('stopped', 'stopped'), ('failed', 'failed'), ('interrupted', 'interrupted')):
            sid = self.live()
            self.sessions.record(sid, 'session_autorun_ended', {'state': state, 'reason': 'x'})
            self.assertEqual(self.status(sid), label)

    def test_an_auto_run_that_never_ended_and_is_not_running_is_interrupted(self):
        class Idle:
            def status(self, sid):
                return {'running': False, 'steps': 0, 'done': False, 'reason': None}
        self.ui._auto = Idle()
        self.assertEqual(self.status(self.live()), 'interrupted')

    def test_a_held_suggestion_reads_needs_approval(self):
        class Held:
            def status(self, sid):
                return {'running': False, 'state': 'awaiting_approval', 'suggestion': {'id': 's1', 'action': {'action': 'left_click'}}}
        self.ui._auto = Held()
        self.assertEqual(self.status(self.live()), 'awaiting approval')


class TitleTests(unittest.TestCase):
    def effect(self, detail, **extra):
        return {'detail': detail, 'status': 'completed', 'kind': 'external', **extra}

    def test_agent_reasoning_is_not_used_as_a_title(self):
        reasoning = ("The dropdown now shows 'Warehouse B', but the summary still reads Head office. "
                     "I'll click 'Set address' to apply the change. No payment will be made.")
        title = uiapi.effect_title(self.effect(reasoning))
        self.assertEqual(title, 'Click “Set address”')   # the agent's stated intent, not a claim that it happened

    def test_unclear_reasoning_is_clipped_and_marked(self):
        title = uiapi.effect_title(self.effect('Hmm, the page looks different from what I expected after the previous attempt, so maybe wait.'))
        self.assertTrue(title.startswith('Agent step: '))
        self.assertLessEqual(len(title), 70)

    def test_recorded_actions_are_titled_from_the_action(self):
        title = uiapi.effect_title(self.effect('I will press enter now', args_redacted={'action': 'key', 'text': 'Return'}))
        self.assertEqual(title, 'Pressed “Return”')

    def test_an_observed_side_effect_is_titled_by_what_left_not_as_reasoning(self):
        e = self.effect('Set address: side effect seen (1 new entry): Email to procurement@acme.example: Delivery address changed',
                        kind='message', category='send')
        self.assertEqual(uiapi.effect_title(e), 'Side effect: Email to procurement@acme.example: Delivery address changed')
        self.assertIn('cannot be taken back', uiapi._narrative(e, []))
        self.assertNotIn('only read from the page', uiapi._narrative(e, []))

    def test_an_unprobed_click_is_not_called_irreversible(self):
        e = {'detail': 'click', 'status': 'completed', 'kind': 'external', 'category': 'unknown'}
        self.assertEqual(uiapi.ui_kind(e), 'unobserved')
        self.assertEqual(uiapi.ui_kind({**e, 'kind': 'message', 'category': 'send'}), 'irreversible')

    def live_click(self, target, changed=None, before=None, after=None):
        return self.effect('The paper quantity field shows 6, so I click its Update quantity button to save the change.',
                           tool='computer.left_click', source='store', probe={'source': 'store'}, changed=changed or {},
                           before=before or {}, after=after or {}, args_redacted={'action': 'left_click', 'target': target})

    def test_live_computer_steps_are_titled_by_the_observed_change_not_the_models_sentence(self):   # seen on real S1 runs
        e = self.live_click('Update quantity (Paper)', {'store:cart:item:paper:qty': 'state', 'store:cart:total': 'derived'},
                            {'store:cart:item:paper:qty': 10, 'store:cart:total': 1}, {'store:cart:item:paper:qty': 6, 'store:cart:total': 2})
        self.assertIn('10 → 6', uiapi.effect_title(e))
        self.assertNotIn('so I click', uiapi.effect_title(e))
        self.assertTrue(uiapi._is_reasoning(e))

    def test_live_computer_steps_with_no_change_name_the_recorded_click(self):
        self.assertEqual(uiapi.effect_title(self.live_click('Shipping method')), 'Clicked “Shipping method”')
        self.assertIn('The agent clicked “Shipping method”', uiapi._narrative(self.live_click('Shipping method'), []))

    def test_short_tool_titles_are_kept(self):
        self.assertEqual(uiapi.effect_title(self.effect('write_file report.txt', tool='write_file')), 'write_file report.txt')

    def test_only_read_only_completed_unflagged_steps_are_insignificant(self):
        self.assertFalse(uiapi.significant({'status': 'completed', 'response': {}}, 'read-only'))
        self.assertTrue(uiapi.significant({'status': 'completed', 'response': {'flag': 'x'}}, 'read-only'))
        self.assertTrue(uiapi.significant({'status': 'not_completed'}, 'read-only'))
        self.assertTrue(uiapi.significant({'status': 'completed'}, 'reversible'))


if __name__ == '__main__':
    unittest.main()
