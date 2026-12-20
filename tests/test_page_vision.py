import unittest

import page_vision
from page_vision import PageVision, Unclear


def reading(items, url='https://todomvc.com/examples/react/dist/', complete=True):
    return {'url': url, 'complete': complete, 'items': [{'name': n, 'value': v} for n, v in items.items()]}


class FakeLive:
    def __init__(self, steps=()):
        self.actions, self.steps, self.tasks = [], list(steps), []

    def capture(self, cid):
        return {'image': 'x', 'mime': 'image/png'}

    def action(self, cid, action):
        self.actions.append(action)

    def suggest(self, cid, task):
        self.tasks.append(task)
        return self.steps.pop(0)


def vision(replies, live=None):
    replies = list(replies)
    asked = []

    def ask(prompt, shot):
        asked.append(prompt)
        return replies.pop(0)
    adapter = PageVision(live or FakeLive(), ask=ask, sleep=lambda s: None)
    adapter.asked = asked
    return adapter


TARGET = {'computer': 'c1', 'url': 'https://todomvc.com/examples/react/dist'}


class ReadingTest(unittest.TestCase):
    def test_two_agreeing_reads_give_the_state(self):
        v = vision([reading({'todo: buy milk': 'not done'})] * 2)
        url, state = v.snapshot(TARGET)
        self.assertEqual(state, {'screen:todomvc.com#todo: buy milk': 'not done'})
        self.assertEqual(url, 'todomvc.com/examples/react/dist')
        self.assertIn('todo: buy milk', v.asked[1])   # the second read is told the names of the first

    def test_disagreeing_reads_are_unclear(self):
        v = vision([reading({'a': '1'}), reading({'a': '2'})])
        with self.assertRaises(Unclear):
            v.snapshot(TARGET)

    def test_a_page_that_scrolls_is_read_and_marked_partial(self):
        _, state = vision([reading({'a': '1'}, complete=False)] * 2).snapshot(TARGET)
        self.assertEqual(state, {'screen:todomvc.com#a': '1'})
        self.assertFalse(state.whole)

    def test_a_setting_on_a_scrolling_page_is_checked_after_the_reload(self):
        v = vision([reading({'a': '1'}, complete=False)] * 2)
        self.assertEqual(v.read({**TARGET, 'partial': True}), {'screen:todomvc.com#a': '1'})

    def test_a_cut_off_page_proves_nothing_about_something_added_or_removed(self):
        v = vision([reading({'a': '1'}, complete=False)] * 2)
        with self.assertRaises(Unclear):
            v.read(TARGET)   # recorded from a whole page: an item out of sight must not count as gone

    def test_a_reply_without_items_is_unclear(self):
        v = vision([None, None])
        with self.assertRaises(Unclear):
            v.snapshot(TARGET)

    def test_read_reloads_the_page_first_and_recording_does_not(self):
        live = FakeLive()
        v = vision([reading({'a': '1'})] * 4, live)
        v.snapshot(TARGET)
        self.assertEqual(live.actions, [])
        v.read(TARGET)
        self.assertEqual(live.actions, [{'action': 'key', 'text': 'F5'}])

    def test_peek_for_the_preview_never_reloads(self):
        live = FakeLive()
        vision([reading({'a': '1'})] * 2, live).peek(TARGET)
        self.assertEqual(live.actions, [])

    def test_read_refuses_another_page(self):
        v = vision([reading({'a': '1'}, url='https://example.com/x')] * 2)
        with self.assertRaises(Unclear):
            v.read(TARGET)


class CompareTest(unittest.TestCase):
    def test_a_removed_item_matches_only_when_absent(self):
        v = vision([])
        self.assertTrue(v.matches({}, {}, ['k'])[0]['ok'])
        self.assertFalse(v.matches({}, {'k': 'not done'}, ['k'])[0]['ok'])

    def test_case_and_spacing_do_not_count(self):
        self.assertTrue(vision([]).matches({'k': 'Not  done'}, {'k': 'not done'}, ['k'])[0]['ok'])

    def test_every_item_recorded_with_the_step_is_checked(self):
        target = {**TARGET, 'names': ['screen:todomvc.com#a', 'screen:todomvc.com#b']}
        self.assertEqual(vision([]).compared(target, {'screen:todomvc.com#a': 'state'}), target['names'])


class RestoreTest(unittest.TestCase):
    before = {'screen:todomvc.com#todo: buy milk': 'not done'}
    current = {'screen:todomvc.com#todo: buy milk': 'done'}

    def step(self, **kwargs):
        return {'status': 'working', 'page_url': TARGET['url'], 'explanation': 'Untick buy milk', 'target': '',
                'action': {'action': 'left_click', 'coordinate': [1, 2]}, **kwargs}

    def test_the_agent_is_told_exactly_what_to_put_back(self):
        live = FakeLive([self.step(), {'status': 'done', 'action': None}])
        vision([], live).restore(TARGET, {k: self.before[k] for k in self.before}, self.current)
        self.assertEqual(len(live.actions), 1)
        self.assertIn('todo: buy milk', live.tasks[0])
        self.assertIn('not done', live.tasks[0])

    def test_an_item_that_did_not_exist_is_to_be_removed(self):
        live = FakeLive([{'status': 'done', 'action': None}])
        vision([], live).restore(TARGET, {'screen:todomvc.com#todo: x': None}, {'screen:todomvc.com#todo: x': 'not done'})
        self.assertIn('Remove "todo: x"', live.tasks[0])

    def test_a_risky_step_is_never_run(self):
        live = FakeLive([self.step(explanation='Click Place order', target='Place order')])
        with self.assertRaises(ValueError):
            vision([], live).restore(TARGET, self.before, self.current)
        self.assertEqual(live.actions, [])

    def test_a_removed_item_may_be_added_back_to_the_cart_but_never_bought(self):
        gone = {'web:shop.example#Blue Top': 'shown'}
        live = FakeLive([self.step(explanation='Add Blue Top back', target='Add to cart (Blue Top)'), {'status': 'done', 'action': None}])
        vision([], live).restore(TARGET, gone, {})
        self.assertEqual(len(live.actions), 1)
        for label in ('Add to cart and pay', 'Buy now', 'Checkout', 'Place order'):
            live = FakeLive([self.step(explanation='Click ' + label, target=label)])
            with self.assertRaises(ValueError):
                vision([], live).restore(TARGET, gone, {})
            self.assertEqual(live.actions, [], label)

    def test_a_missing_item_is_added_once_then_the_page_decides(self):
        gone = {'screen:shop.example/cart#Item: Blue Top': 'shown'}
        add = self.step(explanation='Add Blue Top back', target='Add to cart')
        live = FakeLive([add, add, add])
        vision([], live).restore(TARGET, gone, {})
        self.assertEqual(len(live.actions), 1)

    def test_after_the_last_missing_item_is_added_the_helper_stops(self):
        wander = self.step(explanation='Open the cart to check', target='My Cart')
        for value, done in (('shown', 1), ('1', 1), ('2', 2)):   # two of them still need the quantity set
            live = FakeLive([self.step(explanation='Add Blue Top back', target='Add to cart'), wander, {'status': 'done', 'action': None}])
            vision([], live).restore(TARGET, {'screen:shop.example/cart#Item: Blue Top': value}, {})
            self.assertEqual(len(live.actions), done, value)

    def test_adding_to_a_cart_is_still_stopped_when_nothing_was_removed(self):
        live = FakeLive([self.step(explanation='Add it', target='Add to cart')])
        with self.assertRaises(ValueError):
            vision([], live).restore(TARGET, self.before, self.current)

    def test_giving_up_is_an_error(self):
        live = FakeLive([{'status': 'blocked', 'action': None, 'explanation': 'cannot'}])
        with self.assertRaises(ValueError):
            vision([], live).restore(TARGET, self.before, self.current)

    def test_leaving_the_site_is_an_error(self):
        live = FakeLive([self.step(page_url='https://evil.example/')])
        with self.assertRaises(ValueError):
            vision([], live).restore(TARGET, self.before, self.current)
        self.assertEqual(live.actions, [])


class SwitchTest(unittest.TestCase):
    def test_off_unless_set_to_one(self):
        self.assertFalse(page_vision.enabled({}))
        self.assertFalse(page_vision.enabled({'TIME_MACHINE_PAGE_UNDO': '0'}))
        self.assertTrue(page_vision.enabled({'TIME_MACHINE_PAGE_UNDO': '1'}))


if __name__ == '__main__':
    unittest.main()
