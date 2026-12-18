"""Rules for shell commands, and the snapshot script run for real in a temporary folder."""
import tempfile
import unittest
from pathlib import Path

import agent_tools
import computer_snapshot as snap
import shell_probe as sp
import uiapi
import undo
from scenario_world import World


class CommandTests(unittest.TestCase):
    def test_looking_is_not_recorded(self):
        for c in ('ls -la /data', 'cat a', 'cat a | grep x', 'cat a; ls', 'date +%s'):
            self.assertTrue(sp.only_reads(c), c)
        for c in ('cat a > b', 'date -s x', 'ls; rm a', 'cat $(x)', 'ls &', 'hostname new', '', None, 'python x.py'):
            self.assertFalse(sp.only_reads(c), c)

    def test_pure_file_commands_are_told_apart_from_the_rest(self):
        for c in ('rm -rf /data/x', 'mkdir -p a/b; touch a/b/c', "sed -i 's/a/b/g' /data/x", 'echo hi > notes.txt', 'mv a b && cp b c', 'cp a b 2> /dev/null'):
            self.assertTrue(sp.only_files(c), c)
        for c in ('rm -rf /tmp/x', 'curl x', 'npm install', 'rm $X', 'python x.py', 'sleep 5 &', 'echo a > /etc/x', 'echo a > ../../etc/x', 'cp a b | tee /x',
                  "sed -i 's/a/b/e' x", "sed '1w /tmp/x' a", 'sed -f s x', 'mv -t/tmp a', 'chmod -R 700 .', 'rm .cache/x', 'date -s x', 'rm ~root/x', 'sudo rm x'):
            self.assertFalse(sp.only_files(c), c)

    def test_the_script_fits_maritimes_command_limit(self):
        sent = []

        class Client:
            def call_tool(self, name, args):
                sent.append(args['command'])
                return {'content': [{'type': 'text', 'text': '{"stdout": "{\\"restored\\": 1}"}'}]}
        sp.ShellProbe(Client()).restore({'change': 'a' * 32, 'identity': {}}, {f'file:/data/{n}': 'x' * 60 for n in range(100)}, None)
        self.assertLess(len(sent[0]), sp.MAX_COMMAND)

    def test_a_computer_that_cannot_keep_versions_is_left_alone_after_three_tries(self):
        calls = []

        class Broken:
            def call_tool(self, name, args):
                calls.append(1)
                return {'content': [{'type': 'text', 'text': '{"exit_code": 127, "stdout": "", "stderr": "no python3"}'}]}
        probe, target = sp.ShellProbe(Broken()), {'identity': {'computer_id': 'c'}}
        for _ in range(6):
            with self.assertRaises(ValueError):
                probe.read(target)
        self.assertEqual(len(calls), 3)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / 'a.txt').write_text('one')

    def ask(self, op, **more):
        return snap.main({'op': op, 'roots': [str(self.root)], **more})

    def change(self, act):
        before = self.ask('snap')['snapshot']
        act()
        return self.ask('after', snapshot=before)

    def test_many_files_are_reported_by_folder_and_still_put_back(self):
        (self.root / 'lots').mkdir()
        for n in range(150):
            (self.root / 'lots' / f'{n}.txt').write_text(str(n))

        def wipe():
            for f in (self.root / 'lots').iterdir():
                f.unlink()
        seen = self.change(wipe)
        self.assertLessEqual(len(seen['before']), 100)
        self.ask('restore', change=seen['change'], want=snap.mark(seen['before']))
        self.assertEqual([(self.root / 'lots' / f'{n}.txt').read_text() for n in range(150)], [str(n) for n in range(150)])

    def test_a_change_inside_an_unkept_folder_is_noticed(self):
        (self.root / 'node_modules').mkdir()
        (self.root / 'node_modules' / 'lib.js').write_text('x')
        seen = self.change(lambda: (self.root / 'node_modules' / 'lib.js').write_text('changed'))
        self.assertEqual((seen['change'], [Path(p).name for p in seen['beyond']]), (None, ['node_modules']))

    def test_restore_touches_nothing_when_a_file_moved_on(self):
        (self.root / 'b.txt').write_text('two')
        seen = self.change(lambda: ((self.root / 'a.txt').write_text('X'), (self.root / 'b.txt').write_text('Y')))
        (self.root / 'b.txt').write_text('a person was here')
        self.assertEqual(len(self.ask('restore', change=seen['change'], want=snap.mark(seen['before']))['moved']), 1)
        self.assertEqual((self.root / 'a.txt').read_text(), 'X')

    def test_names_from_outside_cannot_reach_other_files(self):
        with self.assertRaises(RuntimeError):
            self.ask('state', change='../../a.txt')


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)

    def test_sharing_a_computer_links_nothing_by_itself(self):
        self.w.shell('rm photo.bin', lambda r: (r / 'photo.bin').unlink())
        self.w.shell('echo x > docs/plan.txt', lambda r: (r / 'docs' / 'plan.txt').write_bytes(b'x'))
        self.assertEqual(undo.edges(self.w.s.effects(self.w.sid)), [])

    def test_a_file_made_inside_a_made_folder_depends_on_it(self):
        def row(eid, seq, key, before):
            return {'id': eid, 'seq': seq, 'status': 'completed', 'kind': 'change', 'source': 'maritime_shell', 'inverse': 'restore', 'operation_key': eid,
                    'probe': {'target': {'identity': {'computer_id': 'c'}}}, 'changed': {key: 'state'}, 'before': {key: before}, 'after': {key: 'x'}}
        made, inside = row('a', 1, 'file:/data/out', None), row('b', 2, 'file:/data/out/x.txt', None)
        self.assertEqual(undo.edges([made, inside]), [('a', 'b')])
        self.assertEqual(undo.edges([{**made, 'before': {'file:/data/out': 'folder'}}, inside]), [])

    def test_the_dashboard_says_what_is_being_asked(self):
        e, _ = self.w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
        self.w.ask('request_undo', actions=[e])
        asked = next(x for x in self.w.s.effects(self.w.sid) if x.get('tool') == agent_tools.REQUEST)
        said = uiapi.waiting_for(asked)
        self.assertEqual((said['undo'], said['approved']), (True, False))
        self.assertEqual(said['lines'], ['update_ticket on tracker (ticket TCK-1): TCK-1 title → Printer jam'])
        self.assertIsNone(uiapi.waiting_for(self.w.effect(e)))

    def test_made_then_deleted_reads_as_gone(self):
        self.w.shell('mkdir out', lambda r: (r / 'out').mkdir())
        self.w.shell('rmdir out', lambda r: (r / 'out').rmdir())
        self.w.undo()
        text = uiapi.UiApi._outcome(self.w.s.state(self.w.sid))['text']
        self.assertIn('is gone again', text)
        self.assertNotIn('is back to', text)

    def test_a_partly_undone_command_is_not_called_undone(self):
        self.w.shell('python3 b.py', lambda r: (r / 'photo.bin').write_bytes(b'x'))
        self.w.undo()
        out = uiapi.UiApi._outcome(self.w.s.state(self.w.sid))
        self.assertTrue(out['text'].startswith('Partly undone'), out['text'])
        self.assertEqual(out['tone'], 'warn')


if __name__ == '__main__':
    unittest.main()
