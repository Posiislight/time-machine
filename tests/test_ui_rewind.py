"""Browser side of rewinding and finishing a task: what is offered, what is listed, and how values read."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / 'static' / 'ui'


def run(module, expression):
    script = f'import({json.dumps((UI / module).as_uri())}).then(m => console.log(JSON.stringify({expression})))'
    out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, timeout=30, encoding='utf-8')
    return json.loads(out.stdout)


def source(name):
    return (UI / name).read_text(encoding='utf-8')


def step(eid, reversibility, status='completed'):
    return {'id': eid, 'reversibility': reversibility, 'status': status}


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class RewindOfferTests(unittest.TestCase):
    def offer(self, status, effects, **extra):
        return run('rewind.js', f'm.rewindOffer({json.dumps({"status": status, "effects": effects, **extra})})')

    def test_an_ended_task_offers_to_rewind_every_step_it_can(self):
        effects = [step('a', 'read-only'), step('b', 'reversible'), step('c', 'conditional'), step('d', 'irreversible'), step('e', 'reversible', 'undone')]
        for status in ('finished', 'incomplete', 'stopped', 'failed', 'interrupted'):
            self.assertEqual(self.offer(status, effects)['ids'], ['b', 'c'], status)

    def test_going_to_another_page_is_never_counted_as_a_change(self):
        page = {**step('p', 'conditional'), 'page': True}
        said = lambda *effects: self.offer('finished', list(effects))['text']
        self.assertEqual(said(page, step('b', 'conditional'), {**page, 'id': 'q'}), '1 change can be put back, and 2 page visits can be retraced.')
        self.assertEqual(said(page), 'No change to put back. 1 page visit can be retraced.')
        self.assertEqual(said(step('a', 'reversible'), step('b', 'reversible')), '2 changes can be put back, newest first.')

    def test_no_offer_while_working_or_simulated_or_rolling_back(self):
        effects = [step('b', 'reversible')]
        for status in ('running', 'awaiting approval', 'recovering', 'simulated', 'not started'):
            self.assertIsNone(self.offer(status, effects), status)
        self.assertIsNone(self.offer('finished', effects, recovering=True))

    def test_nothing_to_rewind_is_said_plainly_and_truthfully(self):
        self.assertIn('no step in this task changed anything', self.offer('finished', [step('a', 'read-only'), step('n', 'not-run', 'not_completed')])['text'])
        unwatched = self.offer('finished', [step('a', 'unobserved')])
        self.assertEqual(unwatched['ids'], [])
        self.assertIn('stay as they are', unwatched['text'])
        self.assertNotIn('changed anything', unwatched['text'])
        self.assertIn('already', self.offer('finished', [step('a', 'reversible', 'undone')])['text'])

    def test_a_preview_that_reverses_nothing_lists_nothing_as_reversed(self):
        steps = [{'effect': 'a', 'runnable': True}, {'effect': 'b', 'runnable': False, 'source': 'unsupported'}]
        out = run('rewind.js', f'm.reversal({json.dumps({"reverses": 0, "view": {"steps": steps}})})')
        self.assertEqual((out['count'], out['steps'], [s['effect'] for s in out['left']]), (0, [], ['a', 'b']))
        out = run('rewind.js', f'm.reversal({json.dumps({"view": {"steps": steps}})})')   # an older server sends no count
        self.assertEqual((out['count'], [s['effect'] for s in out['steps']], [s['effect'] for s in out['left']]), (1, ['a'], ['b']))

    def test_both_previews_drop_the_confirm_button_when_nothing_would_be_reversed(self):
        for name in ('screens/rollback.js', 'screens/selective.js'):
            text = source(name)
            self.assertIn('reversal(', text, name)
            self.assertIn('NOTHING_TO_UNDO', text, name)
        self.assertIn('This rollback would reverse 0 changes', source('rewind.js'))

    def test_the_workspace_has_one_rewind_button(self):
        text = source('screens/workspace.js')
        self.assertIn('rewindOffer(S.data)', text)
        self.assertEqual(text.count("button('Rewind'"), 1)


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class ContinueTests(unittest.TestCase):
    def test_resuming_after_a_rewind_puts_the_agent_back_to_work(self):
        text = source('screens/recovery.js')
        resume = text[text.index('const resume = async'):text.index('const outcome = rep.outcome')]
        self.assertIn("post('/api/ui/autorun/continue'", resume)
        self.assertIn('out.reason', resume)

    def test_a_rewind_that_reversed_nothing_says_so_and_still_offers_resume(self):
        text = source('screens/recovery.js')
        self.assertIn("tone === 'ok' || accepted || rep.nothing_reversed", text)
        self.assertIn("rep.nothing_reversed ? 'Nothing reversed'", text)

    def test_an_instruction_that_did_not_start_the_agent_says_why(self):
        self.assertIn('out.started === false && out.queued === false', source('screens/workspace.js'))

    def test_the_instruction_box_no_longer_suggests_the_old_demo_text(self):
        self.assertNotIn('keep paper', source('screens/workspace.js'))


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class ReadableTests(unittest.TestCase):
    def test_state_rows_show_names_and_values_not_raw_ids(self):
        before = {'shopify:variant:15623:42:burr-grinder:price': '129.00', 'shopify:product:15623:burr-grinder:status': 'ACTIVE', 'x:1': None}
        rows = run('components.js', f'm.diffRows({json.dumps(before)}, {json.dumps(before)}, "info", null, {{"x:1": "Named by the server"}})')
        self.assertEqual([r['field'] for r in rows], ['Burr grinder price', 'Burr grinder status', 'Named by the server'])
        self.assertEqual([r['before'] for r in rows], ['129.00', 'Active', None])

    def test_the_field_column_can_wrap_instead_of_overlapping_the_value(self):
        css = source('app.css')
        rule = next(line for line in css.splitlines() if line.startswith('.state-field'))
        self.assertIn('overflow-wrap', rule)
        self.assertIn('min-width: 0', rule)

    def test_a_step_that_never_ran_says_so(self):
        self.assertIn("'not-run': ['neutral', 'circle-minus', 'Did not run']", source('components.js'))
        self.assertEqual(run('components.js', 'm.nodeKind({status: "not_completed", reversibility: "not-run"}, 0, 0)'), 'not-run')

    def test_a_task_that_never_started_says_so_with_its_reason(self):
        self.assertIn("'not started': ['neutral', 'Not started']", source('components.js'))
        self.assertIn("['not started', 'Not started']", source('screens/sessions.js'))
        self.assertIn('blocked_reason', source('screens/workspace.js'))


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class ExampleTests(unittest.TestCase):
    def test_examples_cover_other_websites_with_or_without_a_shop(self):
        text = source('screens/demo.js')
        for wanted in ('maritime.sh', 'weather in Lagos', 'todomvc.com/examples/react/dist'):
            self.assertIn(wanted, text)


if __name__ == '__main__':
    unittest.main()
