"""Part 3 end to end with a fake computer: record a change from the screen, rewind it, and only claim what was read."""
import os
import tempfile
import unittest
from unittest import mock

import probes
import undo
from autorun import AutoRun
from chat import Chat
from control import Control
from core import Store
from page_vision import PageVision
from sessions import Sessions

PAGE = 'https://todomvc.com/examples/react/dist/'


class Computer:
    """A page whose list survives a reload; the model's next step comes from `script`."""
    def __init__(self):
        self.items, self.script, self.actions, self.changes = {}, [], [], {}
        self.whole, self.shown = True, None   # shown: the names on screen, when the page scrolls

    def capture(self, cid):
        return {'image': '', 'mime': 'image/png'}

    def ask(self, prompt, shot):
        return {'url': PAGE, 'complete': self.whole, 'items': [{'name': k, 'value': v} for k, v in self.items.items()
                                                               if self.shown is None or k in self.shown]}

    def action(self, cid, action):
        self.actions.append(action)
        change = self.changes.get(tuple(action.get('coordinate') or ()))
        if change:
            change(self.items)

    def suggest(self, cid, task):
        return self.script.pop(0) if self.script else {'status': 'done', 'action': None, 'explanation': 'Done'}


def step(computer, explanation, label, change):
    at = (len(computer.changes) + 1, 2)
    computer.changes[at] = change
    return {'status': 'working', 'page_url': PAGE, 'explanation': explanation, 'target': label,
            'action': {'action': 'left_click', 'coordinate': list(at)}}


class PageUndoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        store = Store(os.path.join(self.tmp.name, 't.db'))
        self.sessions = Sessions(store)
        self.computer = Computer()
        screen = PageVision(self.computer, ask=self.computer.ask, sleep=lambda s: None)
        self.adapters = {'screen': screen}
        self.agent = AutoRun(self.sessions, Control(store), Chat(store), live=self.computer, adapters=self.adapters,
                             sleep=lambda s: None, step_delay=0)
        self.sid = self.sessions.create('todos', {'agent': {'recovery': 'logical', 'state': {'computer': 'c1'}}})
        self.undo = undo.Undo(self.sessions, self.adapters, lambda recipe: None)

    def run_task(self, *steps):
        self.computer.script = list(steps)
        with mock.patch.object(AutoRun, '_computer', lambda *a: 'c1'):
            self.agent.start(self.sid, 'add a todo on ' + PAGE)
            self.agent.wait(self.sid)

    def changed(self):
        return [e for e in self.sessions.effects(self.sid) if e.get('source') == 'screen']

    def test_a_change_is_recorded_and_put_back(self):
        self.run_task(step(self.computer, 'Add buy milk', 'Add', lambda items: items.update({'todo: buy milk': 'not done'})))
        [effect] = self.changed()
        self.assertEqual(undo.classify(effect), 'conditional')
        self.computer.script = [step(self.computer, 'Delete buy milk', '×', lambda items: items.clear())]
        result = self.undo.run_all(self.sid, self.sessions.state(self.sid)['effects'])
        self.assertEqual(result['undone'], [effect['id']])
        self.assertEqual(self.computer.items, {})
        [done] = self.changed()
        self.assertEqual(done['status'], 'undone')
        text = ' '.join(e['detail'] for e in self.sessions.state(self.sid)['events'])
        self.assertIn('Put back, checked on the page', text)
        self.assertNotIn('Confirmed by', text)

    def scrolling(self):
        self.computer.whole = False
        self.computer.items.update({'setting: theme': 'default', 'setting: far down': 'on'})
        self.computer.shown = {'setting: theme'}

    def test_a_setting_on_a_scrolling_page_is_recorded_and_put_back(self):
        self.scrolling()
        self.run_task(step(self.computer, 'Pick dark', 'Dark', lambda items: items.update({'setting: theme': 'dark'})))
        [effect] = self.changed()
        self.computer.script = [step(self.computer, 'Pick default', 'Default', lambda items: items.update({'setting: theme': 'default'}))]
        result = self.undo.run_all(self.sid, self.sessions.state(self.sid)['effects'])
        self.assertEqual(result['undone'], [effect['id']])
        self.assertEqual(self.computer.items['setting: theme'], 'default')

    def test_things_scrolling_into_view_are_not_changes(self):
        self.scrolling()
        def scroll(items):
            self.computer.shown = {'setting: theme', 'setting: far down'}
        self.run_task(step(self.computer, 'Show more', 'More', scroll))
        self.assertEqual(self.changed(), [])

    def test_a_page_that_did_not_change_back_is_not_claimed(self):
        self.run_task(step(self.computer, 'Add buy milk', 'Add', lambda items: items.update({'todo: buy milk': 'not done'})))
        self.computer.script = [step(self.computer, 'Delete buy milk', '×', None)]
        result = self.undo.run_all(self.sid, self.sessions.state(self.sid)['effects'])
        self.assertEqual(result['undone'], [])
        self.assertEqual(result['stopped']['reason'], 'mismatch')

    def test_showing_the_plan_does_not_touch_the_page(self):
        self.run_task(step(self.computer, 'Add buy milk', 'Add', lambda items: items.update({'todo: buy milk': 'not done'})))
        self.adapters['screen']._seen.clear()
        before = len(self.computer.actions)
        [effect] = self.changed()
        plan = self.undo.preview(self.sid, effect['id'])
        self.assertFalse(plan['blocked'], plan['reasons'])
        self.assertEqual(self.computer.actions[before:], [])

    def test_a_value_someone_changed_since_is_left_alone(self):
        self.run_task(step(self.computer, 'Add buy milk', 'Add', lambda items: items.update({'todo: buy milk': 'not done'})))
        self.computer.items['todo: buy milk'] = 'done'
        self.adapters['screen']._seen.clear()
        before = len(self.computer.actions)
        result = self.undo.run_all(self.sid, self.sessions.state(self.sid)['effects'])
        self.assertEqual(result['stopped']['reason'], 'drift')
        self.assertEqual(self.computer.items, {'todo: buy milk': 'done'})
        self.assertEqual(self.computer.actions[before:], [{'action': 'key', 'text': 'F5'}])

    def test_without_the_switch_nothing_is_recorded_from_the_screen(self):
        with mock.patch.dict(os.environ, {'TIME_MACHINE_PAGE_UNDO': ''}):
            self.assertNotIn('screen', probes.registry())
        with mock.patch.dict(os.environ, {'TIME_MACHINE_PAGE_UNDO': '1'}):
            self.assertIn('screen', probes.registry())


if __name__ == '__main__':
    unittest.main()
