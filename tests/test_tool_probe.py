import json
import tempfile
import unittest
from pathlib import Path

import actions
import connections
import tool_probe as tp
from scenario_apps import App, ok, tool
from scenario_world import World


class NameTests(unittest.TestCase):
    def test_split_handles_snake_kebab_camel_and_verb_last(self):
        self.assertEqual(tp.split('update_ticket'), ((), 'update', ('ticket',)))
        self.assertEqual(tp.split('API-patch-page'), (('api',), 'patch', ('page',)))
        self.assertEqual(tp.split('updateProduct'), ((), 'update', ('product',)))
        self.assertEqual(tp.split('issue_read'), ((), 'read', ('issue',)))
        self.assertIsNone(tp.split('commit'))

    def test_only_plain_reads_are_made_unasked(self):
        self.assertTrue(tp.safe_read('get_ticket', {}))
        self.assertTrue(tp.safe_read('anything', {'annotations': {'readOnlyHint': True}}))
        for name, marks in (('get_or_create_ticket', {}), ('get_ticket', {'readOnlyHint': False}), ('get_ticket', {'destructiveHint': True}),
                            ('read_and_delete_message', {}), ('run_query', {}), ('update_ticket', {})):
            self.assertFalse(tp.safe_read(name, {'annotations': marks}), name)

    def test_stamps_are_recognised_and_real_fields_are_not(self):
        for name in ('updated_at', 'updatedAt', 'last_edited_time', 'lastModified', 'meta.version', 'etag'):
            self.assertTrue(tp.volatile(name), name)
        for name in ('status', 'due_date', 'conversion', 'created_by', 'update_policy'):
            self.assertFalse(tp.volatile(name), name)


class ParseTests(unittest.TestCase):
    def test_not_found_is_gone_but_other_errors_are_not(self):
        missing = {'isError': True, 'content': [{'type': 'text', 'text': 'Ticket T-1 not found'}]}
        broken = {'isError': True, 'content': [{'type': 'text', 'text': 'Internal error'}]}
        self.assertEqual(tp.parse(missing), ('gone', None))
        with self.assertRaises(ValueError):
            tp.parse(broken)

    def test_sentences_and_lists_are_not_treated_as_an_object(self):
        for value in ('All good!', [{'id': 1}, {'id': 2}]):
            with self.assertRaises(ValueError):
                tp.parse(ok(value))

    def test_wrapped_and_structured_replies(self):
        self.assertEqual(tp.parse(ok({'ticket': {'id': 'T', 'a': {'b': 1}}})), ('ok', {'id': 'T', 'a.b': 1}))
        self.assertEqual(tp.parse({'structuredContent': {'id': 'T', 'n': 2}}), ('ok', {'id': 'T', 'n': 2}))

    def test_equal_treats_empty_values_alike_but_not_false_or_zero(self):
        self.assertTrue(tp.equal(None, '') and tp.equal([], None) and tp.equal(5, 5.0))
        self.assertFalse(tp.equal(None, False) or tp.equal(None, 0) or tp.equal(True, 1))


class Tags(App):
    """Undoing 'unsubscribe' by name would mean subscribing somebody again."""
    TOOLS = [tool('get_member', ['id'], ['id']), tool('unsubscribe', ['id'], ['id']), tool('subscribe', ['id'], ['id']),
             tool('unpublish_page', ['id'], ['id']), tool('publish_page', ['id'], ['id']), tool('get_page', ['id'], ['id'])]

    def __init__(self):
        super().__init__()
        self.row = {'id': 'm-1', 'live': True}

    def get_member(self, id):
        return ok(self.row)

    get_page = get_member

    def _flip(self, id):
        self.row['live'] = not self.row['live']
        return ok('ok')

    unsubscribe = subscribe = publish_page = unpublish_page = _flip


class SafetyTests(unittest.TestCase):
    def world(self, **kw):
        w = World(**kw)
        self.addCleanup(w.close)
        return w

    def test_an_undo_never_publishes_or_signs_anyone_up(self):
        for name in ('unsubscribe', 'unpublish_page'):
            w = self.world(tags=Tags())
            e, _ = w.do('tags', name, id='m-1')
            self.assertEqual(w.undo(e)[e], 'Unsupported', name)
            self.assertEqual(len([c for c in w.apps['tags'].calls if not c[0].startswith('get_')]), 1)

    def test_a_worked_out_undo_needs_approval_and_a_declared_one_does_not(self):
        w = self.world()
        a, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='x')
        b, _ = w.do('records', 'commit', record='acme', plan='x')
        self.assertTrue(w.preview(a)['steps'][0]['needs_approval'])
        self.assertFalse(w.preview(b)['steps'][0]['needs_approval'])
        with self.assertRaisesRegex(ValueError, 'Approve these steps first'):
            w.undo(a, approve=False)

    def test_capture_off_makes_no_extra_reads(self):
        w = self.world(capture=False)
        w.do('tracker', 'update_ticket', id='TCK-1', title='x')
        self.assertEqual([c[0] for c in w.tracker.calls], ['update_ticket'])

    def test_a_reader_that_keeps_failing_is_left_alone(self):
        w = self.world()
        w.tracker.reads_fail = True
        for n in range(6):
            w.do('tracker', 'update_ticket', id='TCK-1', title=str(n))
        self.assertLessEqual(w.tracker.times('get_ticket'), 3)
        self.assertEqual(w.tracker.times('update_ticket'), 6)

    def test_reads_and_sends_are_not_probed(self):
        w = self.world()
        w.do('tracker', 'get_ticket', id='TCK-1')
        w.do('outbox', 'send_email', to='a@example.com', text='hi')
        self.assertEqual((w.tracker.times('get_ticket'), len(w.outbox.calls)), (1, 1))

    def test_two_possible_readers_means_none_is_guessed(self):
        tools = {'get_user': {'inputSchema': {'properties': {'id': {}}, 'required': ['id']}},
                 'get_team': {'inputSchema': {'properties': {'id': {}}, 'required': ['id']}}}
        self.assertIsNone(tp.Objects._reader('promote', {'id': 'x-1'}, tools))
        self.assertEqual(tp.Objects._reader('promote', {'user_id': 'x-1'}, tools), {'tool': 'get_user', 'args': {'id': 'x-1'}})

    def test_the_preview_names_the_call_and_the_values(self):
        w = self.world()
        e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
        step = w.preview(e)['steps'][0]
        self.assertEqual((step['call']['tool'], step['call']['args']), ('update_ticket', {'id': 'TCK-1', 'title': 'Printer jam'}))
        self.assertEqual(step['expected_changes'], {'tracker/ticket/TCK-1#title': 'Printer jam'})


class RedactionTests(unittest.TestCase):
    def test_ids_are_kept_and_secrets_are_not(self):
        self.assertEqual(actions.redact({'card_id': 'c1', 'card_number': '4242', 'token': 't', 'tokenId': 'x'}),
                         {'card_id': 'c1', 'card_number': '[redacted]', 'token': '[redacted]', 'tokenId': 'x'})


class ConnectionTests(unittest.TestCase):
    def load(self, **up):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'connections.json'
            path.write_text(json.dumps({'upstreams': {'crm': {'url': 'https://crm.example/mcp', **up}}}))
            return connections.load(path)

    def test_a_recovery_rule_is_accepted_and_a_broken_one_is_refused(self):
        rule = {'read': {'tool': 'issue_read', 'args': {'id': '{{args.id}}'}}, 'write': {'tool': 'issue_write', 'args': {'id': '{{args.id}}'}}}
        self.assertEqual(self.load(recover={'issue_write': rule}, capture=False)['upstreams']['crm']['recover'], {'issue_write': rule})
        for bad in ({'recover': {'x': {}}}, {'recover': {'x': {'read': {'tool': 'y'}}}}, {'recover': []}, {'capture': 'yes'}):
            with self.assertRaises(ValueError):
                self.load(**bad)


if __name__ == '__main__':
    unittest.main()
