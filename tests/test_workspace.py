import tempfile
import unittest
from unittest.mock import patch

from core import Store
from sessions import Sessions
from workspace import Workspace
from fakes import FakeProbe
from test_sandboxes import FakeMaritime, make_client


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fake = FakeMaritime()
        self.sessions = Sessions(Store(self.temp.name))
        self.ws = Workspace(self.sessions, make_client(self.fake))

    def tearDown(self):
        self.temp.cleanup()

    def labels(self, sid):
        return [c['label'] for c in self.sessions.state(sid)['checkpoints']]

    def test_every_step_leaves_a_snapshot_and_output(self):
        sid = self.ws.start('Build page')
        out = self.ws.run(sid, 'set page hello')
        self.assertEqual(out['exitCode'], 0)
        self.assertEqual(self.labels(sid), ['Session started', 'After: set page hello'])
        self.assertIn('command', [e['kind'] for e in self.sessions.state(sid)['events']])

    def test_publish_is_verified_and_cannot_be_repeated(self):
        sid = self.ws.start('Build page')
        self.ws.publish(sid, 'release-one')
        effect = self.sessions.state(sid)['effects'][0]
        self.assertEqual(effect['status'], 'completed')
        with self.assertRaises(ValueError):
            self.ws.publish(sid, 'release-one')

    def test_rewind_restores_machine_but_keeps_published_release(self):
        sid = self.ws.start('Build page')
        self.ws.run(sid, 'set page good')
        self.ws.publish(sid, 'release-one')
        self.ws.run(sid, 'set page broken')
        cp = next(c['id'] for c in self.sessions.state(sid)['checkpoints'] if c['label'] == 'After: set page good')
        plan = self.sessions.preview(sid, cp)
        branch = self.ws.rewind(sid, cp, plan['receipt'], True)['id']
        box = self.sessions.state(branch)['document']['resources']['machine']['state']['sandbox']
        self.assertIn('"page": "good"', self.ws.run(branch, 'set other 1')['stdout'])
        self.assertNotEqual(box, self.sessions.state(sid)['document']['resources']['machine']['state']['sandbox'])
        with self.assertRaises(ValueError):
            self.ws.publish(branch, 'release-one')
        self.assertTrue(self.labels(branch)[0].startswith('Restored from'))

    def test_ended_machine_refuses_commands(self):
        sid = self.ws.start('Build page')
        self.ws.end(sid)
        with self.assertRaises(ValueError):
            self.ws.run(sid, 'set a b')

    def test_external_command_stays_unconfirmed_and_blocks_rewind(self):
        sid = self.ws.start('Build page')
        cp = self.sessions.state(sid)['checkpoints'][0]['id']
        self.ws.run(sid, 'set sent yes', external={'kind': 'message', 'description': 'Sent invoice email'})
        self.assertTrue(self.sessions.preview(sid, cp)['blocked'])

    def test_rewind_runs_undo_recipes_and_keeps_the_rest(self):
        computer = '11111111-2222-3333-4444-555555555555'
        sid = self.ws.start_task('Tidy inbox', computer)
        cp = self.sessions.state(sid)['checkpoints'][0]['id']
        with patch('workspace.Live') as live:
            archived = self.ws.do(sid, 'Archived 10 emails', [{'action': 'key', 'text': 'e'}], undo=[{'action': 'key', 'text': 'z'}])
            sent = self.ws.do(sid, 'Sent 2 replies', [{'action': 'key', 'text': 's'}])
            self.sessions.reconcile(sid, archived, 'completed', 'Checked Gmail')
            self.sessions.reconcile(sid, sent, 'completed', 'Checked Sent folder')
            plan = self.sessions.preview(sid, cp)
            self.assertTrue(any('will undo' in w for w in plan['warnings']))
            self.assertTrue(any('cannot undo' in w for w in plan['warnings']))
            branch = self.ws.rewind(sid, cp, plan['receipt'], True)['id']
            self.assertEqual(live.return_value.batch.call_args_list[-1].args[1], [{'action': 'key', 'text': 'z'}])
        status = {e['id']: e['status'] for e in self.sessions.state(branch)['effects']}
        self.assertEqual(status, {archived: 'undone', sent: 'completed'})

    def test_do_with_probe_and_actions_settles(self):
        computer = '11111111-2222-3333-4444-555555555555'
        p = FakeProbe(world={'store:a': 1})
        ws = Workspace(self.sessions, make_client(self.fake), probes={'store': p})
        sid = ws.start_task('Edit cart', computer)
        with patch('workspace.Live') as live:
            live.return_value.batch.side_effect = lambda c, a: p.world.update({'store:a': 2})
            eid = ws.do(sid, 'Set a to 2', [{'action': 'key', 'text': 'x'}], probe={'source': 'store', 'target': {}})
        e = next(x for x in self.sessions.state(sid)['effects'] if x['id'] == eid)
        self.assertEqual((e['status'], e['before'], e['after']), ('completed', {'store:a': 1}, {'store:a': 2}))

    def test_reconcile_completed_rereads_probe(self):
        computer = '11111111-2222-3333-4444-555555555555'
        p = FakeProbe(world={'store:a': 1})
        ws = Workspace(self.sessions, make_client(self.fake), probes={'store': p})
        sid = ws.start_task('Edit cart', computer)
        eid = ws.do(sid, 'Set a to 2', None, probe={'source': 'store', 'target': {}})
        p.world['store:a'] = 2
        ws.reconcile(sid, eid, 'completed', 'Checked the store')
        e = self.sessions.state(sid)['effects'][0]
        self.assertEqual((e['status'], e['after'], e['changed']), ('completed', {'store:a': 2}, {'store:a': 'state'}))

    def test_rewind_only_undoes_actions_after_the_checkpoint(self):
        sid = self.ws.start_task('Tidy inbox', '11111111-2222-3333-4444-555555555555')
        with patch('workspace.Live'):
            early = self.ws.do(sid, 'Archived 10 emails', [{'action': 'key', 'text': 'e'}], undo=[{'action': 'key', 'text': 'z'}])
            self.sessions.reconcile(sid, early, 'completed', 'Checked Gmail')
            cp = self.sessions.checkpoint(sid, 'After archiving')
            plan = self.sessions.preview(sid, cp)
            self.assertFalse(any('Archived' in w for w in plan['warnings']))
            result = self.ws.rewind(sid, cp, plan['receipt'], True)
        self.assertEqual(result['undo']['undone'], [])
        self.assertEqual(self.sessions.state(result['id'])['effects'][0]['status'], 'completed')

    def test_selective_undo_restores_and_checkpoints(self):
        p = FakeProbe(world={'store:a': 1})
        ws = Workspace(self.sessions, make_client(self.fake), probes={'store': p})
        sid = ws.start_task('Edit cart', '11111111-2222-3333-4444-555555555555')
        eid = ws.do(sid, 'Set a to 2', None, probe={'source': 'store', 'target': {}})
        p.world['store:a'] = 2
        ws.settle(sid, eid)
        plan = ws.preview_undo(sid, eid)
        self.assertEqual(ws.undo(sid, eid, plan['receipt'], True)['undone'], [eid])
        self.assertEqual(p.world, {'store:a': 1})
        self.assertEqual(self.labels(sid)[-1], 'After undoing Set a to 2')


if __name__ == '__main__':
    unittest.main()


class StartTaskTargetTests(unittest.TestCase):
    def test_task_session_is_bound_to_the_site_it_names(self):
        import tempfile
        from core import Store
        from sessions import Sessions
        from workspace import Workspace
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(tmp)
            try:
                ws = Workspace(Sessions(store), client=object(), probes={})
                cid = '11111111-2222-3333-4444-555555555555'
                sid = ws.start_task('Open https://shop.test/cart and set pens to 12', cid)
                state = ws.sessions.state(sid)['document']['resources']['agent']['state']
                self.assertEqual(state['target'], {'url': 'https://shop.test/cart', 'host': 'shop.test'})
                other = ws.start_task('Reorder', cid, 'https://given.test/')
                self.assertEqual(ws.sessions.state(other)['document']['resources']['agent']['state']['target']['host'], 'given.test')
                with self.assertRaises(ValueError):
                    ws.start_task('Reorder', cid, 'not a url')
                plain = ws.start_task('Reorder paper', cid)
                self.assertNotIn('target', ws.sessions.state(plain)['document']['resources']['agent']['state'])
            finally:
                store.close()
