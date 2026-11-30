import tempfile
import unittest

import undo
from core import Store
from executor import Executor
from gate import Gate
from patterns import Patterns
from planner import Planner
from sessions import Sessions

TEMPLATE = {'tool': 'delete_contact', 'args': {'contact_id': '{{response.id}}'}, 'check': None}
CHECKED = {'tool': 'set_stage', 'args': {'stage': '{{before.stage}}'}, 'check': {'tool': 'get_deal', 'args': {'id': '{{args.id}}'}}}


class PatternTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.p = Patterns(self.store)

    def test_save_and_lookup_prefers_same_version(self):
        self.p.save('crm', 'create_contact', '1', 'create', TEMPLATE)
        self.p.save('crm', 'create_contact', '2', 'create', TEMPLATE)
        self.assertEqual(self.p.lookup('crm', 'create_contact', '1')['server_version'], '1')
        self.assertEqual(self.p.lookup('crm', 'create_contact', '9')['server_version'], '2')
        self.assertIsNone(self.p.lookup('crm', 'other', '1'))

    def test_literal_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'not recorded'):
            self.p.save('crm', 'create_contact', '1', 'create', {'tool': 'delete_contact', 'args': {'contact_id': 'c9'}, 'check': None})

    def test_trust_rule(self):
        pid = self.p.save('crm', 'set_stage', '1', 'update', CHECKED, confirmed=True)
        pattern = self.p.lookup('crm', 'set_stage', '1')
        self.assertTrue(self.p.trusted(pattern, '1'))
        self.assertFalse(self.p.trusted(pattern, '2'))
        self.assertFalse(self.p.trusted(self.p.lookup('crm', 'create_contact', '1') or {'check': None}, '1'))
        self.p.record(pid, ok=False)
        self.assertFalse(self.p.trusted(self.p.lookup('crm', 'set_stage', '1'), '1'))

    def test_export_import_roundtrip(self):
        self.p.save('crm', 'create_contact', '1', 'create', TEMPLATE)
        items = self.p.export()
        other = Patterns(Store(tempfile.mkdtemp(dir=self.temp.name)))
        self.assertEqual(other.import_(items), 1)
        self.assertEqual(other.lookup('crm', 'create_contact', '1')['args'], TEMPLATE['args'])
        self.assertNotIn('c9', str(items))

    def test_import_rejects_a_malformed_check(self):
        item = {'server': 'crm', 'tool': 'create_contact', 'inverse': {'tool': 'delete_contact', 'args': {'contact_id': '{{response.id}}'}}}
        for bad in ({'tool': 'x'}, {'tool': 1, 'args': {}}, {'tool': 'x', 'args': 'y'}, 'get_contact', ['x']):
            with self.assertRaisesRegex(ValueError, 'Pattern rejected', msg=repr(bad)):
                self.p.import_([{**item, 'check': bad}])
        self.assertIsNone(self.p.lookup('crm', 'create_contact', None))
        self.assertEqual(self.p.import_([{**item, 'check': {'tool': 'get_contact', 'args': {}}}]), 1)

    def test_executor_saves_an_approved_inferred_step(self):
        s = Sessions(self.store)
        sid = s.create('P', {'agent': {'recovery': 'logical', 'state': {}}})
        eid = s.effect(sid, 'c', 'external', 'pending', 'create_contact', meta={
            'category': 'create', 'server': 'crm', 'tool': 'create_contact', 'server_version': '1',
            'args_redacted': {'name': 'Ada'}, 'args_hash': 'c', 'response': {'id': 'c9'}})
        s.reconcile(sid, eid, 'completed', 'Reported by the tool')
        tools = {'create_contact': {'inputSchema': {'type': 'object'}},
                 'delete_contact': {'inputSchema': {'type': 'object', 'properties': {'contact_id': {}}, 'required': ['contact_id']}}}

        class Client:
            def call_tool(self, name, args):
                return {'content': [{'type': 'text', 'text': 'ok'}], 'isError': False}
        planner = Planner(s, {}, tools=lambda server: tools, patterns=self.p)
        ex = Executor(s, Gate(s), planner, undo.Undo(s, {}, lambda r: None), {'crm': Client()}, patterns=self.p)
        plan = planner.plan(sid, effects=[eid])
        self.assertEqual(plan['steps'][0]['source'], 'inferred')
        ex.run(sid, plan['receipt'], [plan['steps'][0]['id']], effects=[eid])
        saved = self.p.lookup('crm', 'create_contact', '1')
        self.assertEqual((saved['tool'], saved['args'], saved['source']), ('delete_contact', {'contact_id': '{{response.id}}'}, 'approved'))


if __name__ == '__main__':
    unittest.main()
