import tempfile
import unittest

import classifier
import native_maritime as nm
import probes
from core import Store
from gate import Gate
from mcp_proxy import McpProxy
from observed import ObservedStore
from sessions import Sessions


class FakeClient:
    def __init__(self, files):
        self.files, self.calls = files, []

    def call_tool(self, name, args):
        self.calls.append((name, args))
        if name == 'read_file':
            if args['path'] not in self.files:
                return {'content': [{'type': 'text', 'text': 'Error: no such file'}], 'isError': True}
            return {'content': [{'type': 'text', 'text': self.files[args['path']]}], 'isError': False}
        if name == 'write_file':
            self.files[args['path']] = args['content']
        if name == 'run_shell':
            self.files.pop(args['command'].split(' -- ')[1].strip("'"), None)
        return {'content': [{'type': 'text', 'text': 'ok'}], 'isError': False}


class NativeTableTests(unittest.TestCase):
    def setUp(self):
        self.table = nm.table()

    def c(self, tool, args=None):
        return classifier.classify('maritime', tool, args or {}, native=self.table)

    def test_categories(self):
        self.assertEqual(self.c('read_file')['category'], 'read')
        self.assertEqual(self.c('write_file', {'path': '/data/a'})['resources'], ['file:default:/data/a'])
        self.assertEqual(self.c('run_shell')['category'], 'machine')
        self.assertEqual(self.c('computer')['category'], 'unknown')
        self.assertEqual(self.c('android', {'action': 'ui_tree'})['category'], 'read')

    def test_write_probe_only_inside_allowed_roots(self):
        probe = self.table['maritime']['write_file']['probe']
        self.assertEqual(probe({'path': '/data/a', 'content': 'x', 'computer_id': 'c1'}),
                         {'source': 'maritime_file', 'target': {'path': '/data/a', 'identity': {'computer_id': 'c1'}}})
        self.assertIsNone(probe({'path': '/etc/passwd', 'content': 'x'}))

    def test_read_file_feeds_observed_values(self):
        reads = self.table['maritime']['read_file']['reads']
        self.assertEqual(reads({'path': '/data/a'}, {'content': [{'type': 'text', 'text': 'hi'}]}), ('file:default:/data/a', {'file:/data/a': 'hi'}))

    def test_live_tool_list_is_classified(self):
        # tools seen in Maritime's live tools/list on 2026-12-01, which carries no annotations
        for tool in ('delete_computer', 'start_swarm', 'cancel_swarm', 'create_ephemeral_sandbox'):
            self.assertEqual(self.c(tool)['category'], 'machine', tool)
        for tool in ('list_swarms', 'get_swarm', 'get_swarm_results'):
            self.assertEqual(self.c(tool)['category'], 'read', tool)

    def test_machine_tools_are_kept_not_planned(self):
        import planner
        self.assertIn('machine', planner.KEPT_CATEGORIES)

    def test_write_probe_skips_non_text_encodings(self):
        probe = self.table['maritime']['write_file']['probe']
        for text in (None, 'utf-8', 'UTF8', 'text'):
            args = {'path': '/data/a', 'content': 'x'}
            if text is not None:
                args['encoding'] = text
            self.assertIsNotNone(probe(args), text)
        for other in ('base64', 'binary', 'latin-1'):
            self.assertIsNone(probe({'path': '/data/a', 'content': 'eA==', 'encoding': other}), other)

    def test_file_resources_carry_identity(self):
        self.assertEqual(self.c('write_file', {'path': '/data/a', 'computer_id': 'c1', 'user_id': 'u'})['resources'], ['file:c1:/data/a'])
        self.assertEqual(self.c('write_file', {'path': '/data/a', 'user_id': 'u'})['resources'], ['file:u:/data/a'])
        reads = self.table['maritime']['read_file']['reads']
        self.assertEqual(reads({'path': '/data/a', 'computer_id': 'c2'}, {'content': [{'type': 'text', 'text': 'hi'}]}),
                         ('file:c2:/data/a', {'file:/data/a': 'hi'}))


class TwoComputers:
    server_info = {'version': '1'}

    def __init__(self):
        self.files, self.calls = {('c1', '/data/cfg'): 'A-CONTENT', ('c2', '/data/cfg'): 'B-ORIGINAL'}, []

    def list_tools(self):
        return [{'name': n, 'inputSchema': {'type': 'object'}} for n in ('read_file', 'write_file', 'run_shell')]

    def call_tool(self, name, args):
        self.calls.append((name, dict(args)))
        key = (args.get('computer_id'), args['path'])
        if name == 'read_file':
            return {'content': [{'type': 'text', 'text': self.files[key]}], 'isError': False}
        self.files[key] = args['content']
        return {'content': [{'type': 'text', 'text': 'ok'}], 'isError': False}


class ComputerScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.s, seen, self.f = Sessions(self.store), ObservedStore(self.store), TwoComputers()
        adapters = probes.registry()
        adapters['maritime_file'] = nm.FileProbe(self.f)
        gate = Gate(self.s, adapters, {}, seen, 30)
        self.p = McpProxy(gate, self.s, {'maritime': self.f}, nm.table('maritime'), (), seen)
        self.sid = self.s.create('x', {'agent': {'recovery': 'logical', 'state': {}}})

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _write_after_read(self, read_on, write_on):
        self.p.call(self.sid, 'read_file', {'path': '/data/cfg', 'computer_id': read_on}, {})
        self.f.calls.clear()
        self.p.call(self.sid, 'write_file', {'path': '/data/cfg', 'content': 'NEW', 'computer_id': write_on}, {})
        return next(e for e in self.s.effects(self.sid) if e.get('tool') == 'write_file')

    def test_read_on_one_computer_is_not_before_state_on_another(self):
        e = self._write_after_read('c1', 'c2')
        self.assertEqual(e['before'], {'file:/data/cfg': 'B-ORIGINAL'})
        self.assertEqual(self.f.calls[0], ('read_file', {'path': '/data/cfg', 'computer_id': 'c2'}))   # probed fresh

    def test_read_on_same_computer_is_not_trusted_as_before_state(self):
        e = self._write_after_read('c1', 'c1')
        self.assertEqual(e['before'], {'file:/data/cfg': 'A-CONTENT'})
        self.assertEqual([c[0] for c in self.f.calls][:2], ['read_file', 'write_file'])   # fresh read before the write


class FileProbeTests(unittest.TestCase):
    def test_read_existing_missing_and_too_large(self):
        p = nm.FileProbe(FakeClient({'/data/a': 'hello', '/data/big': 'x' * 300_000}))
        self.assertEqual(p.read({'path': '/data/a'}), {'file:/data/a': 'hello'})
        self.assertEqual(p.read({'path': '/data/none'}), {'file:/data/none': None})
        self.assertEqual(p.read({'path': '/data/big'}), {'file:/data/big': nm.TOO_LARGE})

    def test_restore_writes_back_or_removes(self):
        client = FakeClient({'/data/a': 'new', '/data/b': 'made'})
        p = nm.FileProbe(client)
        p.restore({'path': '/data/a'}, {'file:/data/a': 'old'}, {})
        p.restore({'path': '/data/b'}, {'file:/data/b': None}, {})
        self.assertEqual(client.files, {'/data/a': 'old'})
        self.assertEqual(client.calls[-1], ('run_shell', {'command': 'rm -f -- /data/b'}))

    def test_too_large_cannot_be_restored(self):
        with self.assertRaisesRegex(ValueError, 'too large'):
            nm.FileProbe(FakeClient({})).restore({'path': '/data/a'}, {'file:/data/a': nm.TOO_LARGE}, {})

    def test_restore_without_recorded_state_is_refused(self):
        client = FakeClient({'/data/a': 'new'})
        with self.assertRaisesRegex(ValueError, 'No recorded earlier state'):
            nm.FileProbe(client).restore({'path': '/data/a'}, {}, {})
        self.assertEqual(client.calls, [])

    def test_identity_cannot_override_path_or_content(self):
        client = FakeClient({'/data/a': 'hello'})
        p = nm.FileProbe(client)
        p.read({'path': '/data/a', 'identity': {'path': '/etc/passwd', 'computer_id': 'c1'}})
        self.assertEqual(client.calls[-1], ('read_file', {'path': '/data/a', 'computer_id': 'c1'}))
        p.restore({'path': '/data/a', 'identity': {'path': '/etc/passwd', 'content': 'evil'}}, {'file:/data/a': 'old'}, {})
        self.assertEqual(client.calls[-1], ('write_file', {'path': '/data/a', 'content': 'old'}))

    def test_only_file_not_found_means_missing(self):
        class Says:
            def __init__(self, text):
                self.text = text

            def call_tool(self, name, args):
                return {'content': [{'type': 'text', 'text': self.text}], 'isError': True}
        for text in ('Error: No such file or directory', 'ENOENT: open /data/a', 'file /data/a not found',
                     'File does not exist', 'path does not exist'):
            self.assertEqual(nm.FileProbe(Says(text)).read({'path': '/data/a'}), {'file:/data/a': None}, text)
        for text in ('computer not found', 'user does not exist', 'session not found'):
            with self.assertRaises(ValueError, msg=text):
                nm.FileProbe(Says(text)).read({'path': '/data/a'})

    def test_paths_outside_roots_are_refused(self):
        for bad in ('/etc/passwd', '/data/../etc/passwd', 'data/a'):
            with self.assertRaises(ValueError):
                nm.FileProbe(FakeClient({})).read({'path': bad})


if __name__ == '__main__':
    unittest.main()


class ComputerSubActionTests(unittest.TestCase):
    def c(self, tool, args):
        return classifier.classify('maritime', tool, args, native=nm.table('maritime'))['category']

    def test_looking_is_read_and_acting_is_unknown(self):
        """Architecture P1-2: a second identical screenshot needed approval because 'computer' was always unknown."""
        for action in ('screenshot', 'zoom', 'cursor_position', 'scroll', 'wait'):
            self.assertEqual(self.c('computer', {'action': action}), 'read', action)
        for action in ('left_click', 'type', 'key', 'double_click', None):
            self.assertEqual(self.c('computer', {'action': action}), 'unknown', action)
        self.assertEqual(self.c('computer_batch', {'actions': [{'action': 'screenshot'}, {'action': 'scroll'}]}), 'read')
        self.assertEqual(self.c('computer_batch', {'actions': [{'action': 'screenshot'}, {'action': 'left_click'}]}), 'unknown')
        self.assertEqual(self.c('computer_batch', {}), 'unknown')
