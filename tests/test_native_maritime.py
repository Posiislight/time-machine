import unittest

import classifier
import native_maritime as nm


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
        self.assertEqual(self.c('write_file', {'path': '/data/a'})['resources'], ['file:/data/a'])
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
        self.assertEqual(reads({'path': '/data/a'}, {'content': [{'type': 'text', 'text': 'hi'}]}), ('file:/data/a', {'file:/data/a': 'hi'}))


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

    def test_paths_outside_roots_are_refused(self):
        for bad in ('/etc/passwd', '/data/../etc/passwd', 'data/a'):
            with self.assertRaises(ValueError):
                nm.FileProbe(FakeClient({})).read({'path': bad})


if __name__ == '__main__':
    unittest.main()
