"""Rewind from the page's own contents: what counts as a change, and every way an undo could be claimed without having happened."""
import copy
import os
import tempfile
import unittest

import probes
import undo
from autorun import AutoRun
from chat import Chat
from control import Control
from core import Store
from page_state import PageState, Unclear, saved_changes
from sessions import Sessions

PAGE = 'https://shop.example/settings'


class Site:
    """A browser on one site. `kept` survives opening the page again; `shown` is what the open page holds."""
    def __init__(self):
        self.kept = {'controls': {'Theme': 'Light', 'Beta': 'off'}, 'rows': {'Milk': 'shown'}, 'headings': ['Settings'], 'local': {}, 'cookies': {}}
        self.url, self.doc, self.clicked, self.opened, self.restless = PAGE, 1, None, [], {}
        self.shown, self.on_set, self.redirect, self.broken, self.hidden = copy.deepcopy(self.kept), None, None, False, set()

    def page(self, cid, args):
        if args.get('open'):
            for part in ('local', 'cookies'):
                for k, v in (args.get(part) or {}).items():
                    self.kept[part].pop(k, None) if v is None else self.kept[part].__setitem__(k, v)
            self.opened.append(args['open'])
            self.url, self.doc, self.shown = self.redirect or args['open'], self.doc + 1, copy.deepcopy(self.kept)
            self.sync()
        if args.get('set') and self.on_set:
            self.on_set(self, args['set'])
        out = copy.deepcopy(self.shown)
        if self.broken:
            out.update(controls={}, rows={}, headings=['Something went wrong'])
        out['controls'] = {k: v for k, v in out['controls'].items() if k not in self.hidden}
        return {**out, 'url': self.url, 'doc': self.doc, 'clicked': self.clicked, 'restless': self.restless}

    def sync(self):
        pass

    def save(self, part, key, value):
        self.kept[part][key] = self.shown[part][key] = value

    # what autorun asks of a computer
    def action(self, cid, action):
        self.step()


class Recorded(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        store = Store(os.path.join(tmp.name, 't.db'))
        self.site = Site()
        self.web = PageState(self.site)
        self.sessions = Sessions(store)
        self.agent = AutoRun(self.sessions, Control(store), Chat(store), live=self.site, adapters={'web': self.web}, sleep=lambda s: None)
        self.sid = self.sessions.create('t', {'agent': {'recovery': 'logical', 'state': {'computer': 'c1', 'target': {'url': PAGE, 'host': 'shop.example'}}}})
        self.undo = undo.Undo(self.sessions, {'web': self.web}, None)

    def click(self, change):
        self.site.step = change
        self.agent.manual(self.sid, 'c1', {'action': 'left_click', 'coordinate': [5, 5]}, 'Click')
        return self.sessions.effects(self.sid)[-1]

    def rewind(self):
        return self.undo.run_all(self.sid, self.sessions.state(self.sid)['effects'])

    def evidence(self):
        return [e['detail'] for e in self.sessions.state(self.sid)['events'] if e['kind'] == 'undone']

    def theme(self):
        self.site.save('controls', 'Theme', 'Dark')
        self.site.save('local', 'theme', 'dark')


class ChangeTest(Recorded):
    def follow_storage(self):   # the page shows what its saved value says, as real ones do
        self.site.sync = lambda: self.site.shown['controls'].__setitem__('Theme', 'Dark' if self.site.kept['local'].get('theme') == 'dark' else 'Light')

    def test_a_saved_setting_is_recorded_put_back_and_read_again(self):
        self.follow_storage()
        e = self.click(self.theme)
        self.assertEqual(undo.classify(e), 'conditional')
        self.assertEqual((e['before']['web:shop.example#Theme'], e['after']['web:shop.example#Theme']), ('Light', 'Dark'))
        self.assertEqual(self.rewind()['undone'], [e['id']])
        self.assertNotIn('theme', self.site.kept['local'])
        self.assertIn('Put back, checked on the page: 2 of 2', self.evidence()[0])

    def test_a_setting_that_is_not_on_screen_is_still_seen(self):
        e = self.click(lambda: self.site.save('local', 'theme', 'dark'))
        self.assertEqual(undo.classify(e), 'conditional')
        self.rewind()
        self.assertNotIn('theme', self.site.kept['local'])

    def test_a_site_that_writes_the_new_value_back_is_not_claimed(self):
        self.click(self.theme)
        self.site.sync = lambda: (self.site.save('local', 'theme', 'dark'), self.site.save('controls', 'Theme', 'Dark'))
        result = self.rewind()
        self.assertEqual((result['undone'], self.evidence()), ([], []))
        self.assertEqual(result['stopped']['reason'], 'mismatch')

    def test_a_setting_kept_by_the_site_is_put_back_with_the_same_control(self):
        e = self.click(lambda: self.site.save('controls', 'Beta', 'on'))
        self.site.on_set = lambda site, want: [site.save('controls', k, v) for k, v in want.items()]
        self.assertEqual(self.rewind()['undone'], [e['id']])
        self.assertEqual(self.site.kept['controls']['Beta'], 'off')

    def test_a_control_that_goes_back_only_until_the_page_is_opened_again_is_not_claimed(self):
        self.click(lambda: self.site.save('controls', 'Beta', 'on'))
        self.site.on_set = lambda site, want: site.shown['controls'].update(want)
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_a_value_someone_changed_since_is_left_alone(self):
        self.follow_storage()
        self.click(self.theme)
        self.site.save('local', 'theme', 'sepia')
        self.assertEqual(self.rewind()['stopped']['reason'], 'drift')
        self.assertEqual(self.site.kept['local']['theme'], 'sepia')

    def test_a_change_the_site_forgot_is_not_called_put_back(self):
        self.click(lambda: self.site.shown['controls'].__setitem__('Beta', 'on'))
        self.rewind()
        self.assertIn('had not kept this change', self.evidence()[0])
        self.assertNotIn('Put back', self.evidence()[0])

    def test_an_error_page_does_not_prove_a_row_is_gone(self):
        self.click(lambda: self.site.save('rows', 'Eggs', 'shown'))
        self.site.broken = True
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_a_sign_in_page_instead_of_the_page_is_not_claimed(self):
        self.click(self.theme)
        self.site.redirect = 'https://shop.example/login'
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_a_control_no_longer_shown_is_never_counted_as_back(self):
        self.click(lambda: self.site.save('controls', 'Beta', 'on'))
        self.site.hidden = {'Beta'}
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_typing_belongs_to_the_step_that_saves_it(self):
        self.site.kept['controls']['Name'] = self.site.shown['controls']['Name'] = 'Ada'
        self.site.step = lambda: self.site.shown['controls'].__setitem__('Name', 'Bea')
        self.agent.manual(self.sid, 'c1', {'action': 'type', 'text': 'Bea'}, 'Type the name')
        e = self.click(lambda: self.site.kept['controls'].__setitem__('Name', 'Bea'))
        self.assertEqual(e['before']['web:shop.example#Name'], 'Ada')

    def test_a_change_that_shows_late_is_still_recorded(self):
        real, reads = self.site.page, []
        def page(cid, args):
            reads.append(args)
            if len(reads) == 3:
                self.site.save('controls', 'Beta', 'on')
            return real(cid, args)
        self.site.page = page
        self.assertTrue(self.click(lambda: None)['changed'])

    def typed(self, change, action=None):
        self.site.step = change
        self.agent.manual(self.sid, 'c1', action or {'action': 'triple_click', 'coordinate': [5, 5], 'text': '3'}, 'Type 3')
        return self.sessions.effects(self.sid)[-1]

    def test_typing_over_a_field_is_not_a_change_until_something_saves_it(self):
        self.site.kept['controls']['Quantity'] = self.site.shown['controls']['Quantity'] = '1'
        first = self.typed(lambda: self.site.shown['controls'].__setitem__('Quantity', '3'))
        self.assertFalse(first['changed'])
        def update():
            self.site.doc += 1
            self.site.kept['controls']['Quantity'] = '3'
        second = self.click(update)
        self.assertEqual((second['before']['web:shop.example#Quantity'], second['after']['web:shop.example#Quantity']), ('1', '3'))

    def test_a_site_that_saves_while_typing_is_offered_at_that_step(self):
        e = self.typed(lambda: self.site.save('local', 'note', 'milk'), {'action': 'type', 'text': 'milk'})
        self.assertEqual(undo.classify(e), 'conditional')
        self.assertEqual(self.rewind()['undone'], [e['id']])
        self.assertNotIn('note', self.site.kept['local'])

    def test_two_changes_in_one_saved_value_are_rewound_newest_first(self):
        self.click(lambda: self.site.save('local', 'prefs', '{"a":1}'))
        self.click(lambda: self.site.save('local', 'prefs', '{"a":1,"b":2}'))
        self.assertEqual(len(self.rewind()['undone']), 2)
        self.assertNotIn('prefs', self.site.kept['local'])


class NotAChangeTest(Recorded):
    def go(self):
        self.site.url, self.site.doc = 'https://shop.example/about', 2

    def test_moving_to_another_page_is_returned_to_not_undone(self):
        e = self.click(self.go)
        self.assertEqual(undo.classify(e), 'conditional')
        self.rewind()
        self.assertEqual(self.site.url, PAGE)
        self.assertIn('Returned to page: ' + PAGE, self.evidence()[0])
        self.assertNotIn('Put back', self.evidence()[0])

    def test_a_page_that_could_not_be_returned_to_is_not_claimed(self):
        self.click(self.go)
        self.site.redirect = 'https://shop.example/login'
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_visit_counters_are_not_changes(self):
        def visit():
            self.go()
            for k, v in (('_ga', '1.2'), ('session_id', 'x'), ('app:lastSeen', '1796254718000'), ('CentralNoticeKV|impression', '3')):
                self.site.save('local', k, v)
        self.assertIn('Page ', list(self.click(visit)['changed'])[0])

    def test_what_a_page_saves_while_loading_is_not_this_step(self):
        def reload():
            self.site.doc = 2
            self.site.save('cookies', 'PHP_ENGINE|x|/', {'value': '8.5'})
            self.site.save('local', 'ext-quicksurvey-a', '54d7cf03')
        self.assertFalse(self.click(reload)['changed'])

    def test_a_preference_saved_by_a_link_that_opens_a_page_is_a_change(self):
        def choose():
            self.go()
            self.site.save('cookies', 'site_lang|x|/', {'value': 'fr'})
        self.assertIn('web:shop.example#Saved setting site_lang', self.click(choose)['changed'])

    def test_a_garbled_action_is_asked_for_again_not_shown_for_approval(self):
        replies = [{'status': 'working', 'explanation': 'Pick Dark', 'action': {'   ': ' click', 'coordinate': [1, 2]}}, {'status': 'done', 'action': None, 'explanation': 'Done'}]
        self.site.suggest = lambda cid, task: replies.pop(0)
        self.site.step = lambda: None
        self.agent.start(self.sid, 'pick dark')
        self.agent.wait(self.sid)
        self.assertEqual(self.agent.status(self.sid)['state'], 'completed')

    def test_something_that_moves_by_itself_is_not_this_step(self):
        self.site.restless = {'controls': ['Beta']}
        self.assertFalse(self.click(lambda: self.site.save('controls', 'Beta', 'on'))['changed'])

    def test_a_list_being_loaded_is_not_an_edit(self):
        self.assertFalse(self.click(lambda: [self.site.save('rows', f'Story {i}', 'shown') for i in range(30)])['changed'])

    def test_a_sent_form_is_shown_as_not_reversible(self):
        self.site.clicked = {'submits': True, 'method': 'post', 'label': 'Send message'}
        e = self.click(self.go)
        self.assertEqual(undo.classify(e), 'irreversible')
        self.assertEqual(self.rewind()['undone'], [])

    def test_a_sent_form_that_also_shows_a_new_row_is_not_reversible(self):
        self.site.clicked = {'submits': True, 'method': 'post', 'label': 'Post comment'}
        def post():
            self.site.doc = 2
            self.site.save('rows', 'my comment', 'shown')
        self.assertEqual(undo.classify(self.click(post)), 'irreversible')


class NothingToClaimTest(Recorded):
    def test_a_value_too_large_to_write_back_is_never_offered_alone(self):
        e = self.click(lambda: self.site.save('local', 'app-code', {'big': 90000, 'crc': 5}))
        self.assertFalse(e['changed'])
        self.assertEqual(self.rewind()['undone'], [])

    def test_a_large_value_that_stays_changed_stops_the_claim(self):
        def both():
            self.theme()
            self.site.save('local', 'notes', {'big': 90000, 'crc': 5})
        self.click(both)
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_every_recorded_value_really_differs(self):
        e = self.click(self.theme)
        for k in e['changed']:
            self.assertNotEqual(e['before'].get(k), e['after'].get(k), k)


    def test_a_row_out_of_reach_in_a_very_long_list_is_not_gone(self):
        self.click(lambda: self.site.save('rows', 'Eggs', 'shown'))
        real = self.site.page
        def page(cid, args):
            out = real(cid, args)
            out['rows'] = {'Milk': 'shown', **{f'row {i}': 'shown' for i in range(149)}}
            return out
        self.site.page = page
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_a_half_broken_page_proves_nothing(self):
        self.site.kept['rows'].update({f'Item {i}': 'shown' for i in range(5)})
        self.site.shown['rows'].update(self.site.kept['rows'])
        self.click(lambda: self.site.save('rows', 'Eggs', 'shown'))
        self.site.kept['rows'].clear()   # the list did not load; only the heading and the menu did
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_a_setting_named_like_a_clock_is_still_a_setting(self):
        e = self.click(lambda: self.site.save('local', 'prefs', '{"dateFormat":"DD/MM","lastSeen":1796254718000}'))
        self.site.save('local', 'prefs', '{"dateFormat":"MM/DD","lastSeen":1796254719000}')
        self.assertEqual(self.rewind()['stopped']['reason'], 'drift', e['changed'])

    def test_what_a_sent_message_added_is_not_blamed_on_the_next_click(self):
        for i, category in enumerate(('send', 'financial')):
            with self.subTest(category):
                self.site.step = lambda: self.site.shown['controls'].__setitem__('Note', 'hi')
                self.agent.manual(self.sid, 'c1', {'action': 'type', 'text': 'hi'}, 'Type hi')
                run = self.agent._runs[self.sid]
                self.site.step = lambda: self.site.save('rows', f'hi (sent {i})', 'shown')
                self.agent._dispatch(self.sid, run, {'explanation': 'Send', 'target': 'Send', 'page_url': PAGE, 'action': {'action': 'left_click', 'coordinate': [5, 5]}},
                                     approved=True, category=category, key=f'k{i}')
                self.assertFalse(self.click(lambda: None)['changed'])


class CartTest(Recorded):
    """A cart page shows the goods as rows with a quantity box, and a count that says nothing about which item it was."""
    def cart(self, **goods):
        self.site.kept['controls'] = {**{k.replace('_', ' '): str(v) for k, v in goods.items()}, 'Items in cart': str(sum(goods.values()))}
        self.site.shown = copy.deepcopy(self.site.kept)

    def test_the_item_that_left_the_cart_is_named_not_only_the_count(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Noir_jacket=1))
        self.assertEqual(e['before'].get('web:shop.example#Item: Striped top'), '1')

    def test_one_more_of_another_item_is_not_the_removed_one_back(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Noir_jacket=1))
        self.web.by_hand = Hand(lambda: self.cart(Noir_jacket=2))
        self.assertEqual((self.undo.reverse_one(self.sid, e), self.evidence()), ('failed', []))

    def test_the_removed_item_back_in_the_cart_counts(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Noir_jacket=1))
        self.web.by_hand = Hand(lambda: self.cart(Striped_top=1, Noir_jacket=1))
        self.assertEqual(self.rewind()['undone'], [e['id']])

    def test_the_helper_is_told_the_item_never_the_count(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Noir_jacket=1))
        self.web.by_hand = Hand(lambda: self.cart(Striped_top=1, Noir_jacket=1))
        self.undo.reverse_one(self.sid, e)
        self.assertEqual(self.web.by_hand.asked, {'web:shop.example#Striped top': '1'})

    def test_an_add_the_site_missed_is_tried_once_more(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Noir_jacket=1))
        tries = []
        self.web.by_hand = Hand(lambda: tries.append(1) or len(tries) == 2 and self.cart(Striped_top=1, Noir_jacket=1))
        self.assertEqual((self.undo.reverse_one(self.sid, e), len(tries)), (None, 2))

    def test_it_is_tried_twice_at_most_and_then_reported(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Noir_jacket=1))
        tries = []
        self.web.by_hand = Hand(lambda: tries.append(1))
        self.assertEqual((self.undo.reverse_one(self.sid, e), len(tries), self.evidence()), ('mismatch', 2, []))

    def test_a_title_shown_three_times_is_one_landmark(self):
        self.site.kept.update(controls={'The Book': 'on'}, rows={}, headings=['The Book', 'The Book'])
        self.site.shown = copy.deepcopy(self.site.kept)
        e = self.click(lambda: self.site.save('local', 'theme', 'navy'))
        self.assertEqual(self.rewind()['undone'], [e['id']])

    def test_putting_one_thing_back_must_not_change_another(self):
        self.cart(Striped_top=1, Noir_jacket=1)
        e = self.click(lambda: self.cart(Striped_top=3, Noir_jacket=1))
        self.web.by_hand = Hand(lambda: self.cart(Striped_top=1, Noir_jacket=1) or self.site.kept['rows'].pop('Milk'))
        self.assertEqual((self.undo.reverse_one(self.sid, e), self.evidence()), ('failed', []))

    def test_a_count_alone_is_not_offered_because_it_does_not_say_which_item(self):
        self.site.kept['controls']['Items in cart'] = self.site.shown['controls']['Items in cart'] = '2'
        self.click(lambda: self.site.save('controls', 'Items in cart', '3'))
        e = self.sessions.effects(self.sid)[-1]
        self.assertNotIn(undo.classify(e), ('reversible', 'conditional'))
        self.assertIn('which item', ' '.join(str(x['detail']) for x in self.sessions.state(self.sid)['events'] if x['kind'] == 'irreversible_side_effect'))

    def test_the_first_item_in_an_empty_cart_can_only_be_that_one(self):
        self.site.kept['controls']['Items in cart'] = self.site.shown['controls']['Items in cart'] = '0'
        e = self.click(lambda: self.site.save('controls', 'Items in cart', '1'))
        self.web.by_hand = Hand(lambda: self.site.save('controls', 'Items in cart', '0'))
        self.assertEqual(self.rewind()['undone'], [e['id']])


class ReviewTest(Recorded):
    """Holes an independent review proved: each once ended in a claim that was not true."""
    def reset(self, **parts):
        for k, v in parts.items():
            self.site.kept[k] = dict(v)
        self.site.shown = copy.deepcopy(self.site.kept)

    def test_an_added_row_not_listed_on_reopening_is_not_proof_it_is_gone(self):
        self.click(lambda: self.site.shown['rows'].__setitem__('Work', 'shown'))   # the server has it; page one does not list it
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_a_changed_control_that_is_not_shown_afterwards_is_not_put_back(self):
        self.click(lambda: (self.site.save('controls', 'Beta', 'on'), self.site.save('local', 'panel', 'open')))
        self.site.hidden = {'Beta'}
        self.assertEqual((self.rewind()['undone'], self.evidence()), ([], []))

    def test_an_address_that_acts_when_opened_is_never_opened_again(self):
        for address in (PAGE + '?add-to-cart=123', 'https://shop.example/cart/add/5', 'https://shop.example/item/5/delete', 'https://shop.example/logout'):
            for change in (lambda: setattr(self.site, 'url', 'https://shop.example/about'), lambda: self.site.save('local', 'theme', str(len(self.site.opened)) + address)):
                with self.subTest(address):
                    self.site.url, self.site.opened = address, []
                    e = self.click(change)
                    self.assertNotIn(undo.classify(e), ('reversible', 'conditional'))
                    self.assertEqual(self.site.opened, [])

    def test_using_a_control_again_must_not_switch_another(self):
        self.reset(controls={'Beta': 'off', 'Sounds': 'on'})
        e = self.click(lambda: self.site.save('controls', 'Beta', 'on'))
        self.site.on_set = lambda s, w: [s.save('controls', 'Beta', 'off'), s.save('controls', 'Sounds', 'off')]
        self.assertEqual((self.undo.reverse_one(self.sid, e), self.evidence()), ('failed', []))

    def test_the_helper_must_not_leave_extra_things_behind(self):
        self.reset(rows={'Milk': 'shown', 'Eggs': 'shown'})
        e = self.click(lambda: (self.site.kept['rows'].pop('Eggs'), self.site.shown['rows'].pop('Eggs')))
        self.web.by_hand = Hand(lambda: [self.site.save('rows', k, 'shown') for k in ('Eggs', 'Egs')])
        self.assertEqual((self.undo.reverse_one(self.sid, e), self.evidence()), ('failed', []))

    def test_an_add_under_another_name_is_not_repeated(self):
        self.reset(rows={'Milk': 'shown', 'Eggs': 'shown'})
        e = self.click(lambda: (self.site.kept['rows'].pop('Eggs'), self.site.shown['rows'].pop('Eggs')))
        tries = []
        self.web.by_hand = Hand(lambda: tries.append(1) or self.site.save('rows', 'Eggs, large', 'shown'))
        self.assertEqual((self.undo.reverse_one(self.sid, e), len(tries)), ('failed', 1))

    def test_a_later_edit_to_a_number_or_a_date_is_not_overwritten(self):
        old = '{"theme":"light","sessionTime":25,"dueDate":"2026-12-21T09:00:00Z","itemCount":2}'
        for a, b in (('25', '50'), ('2026-12-21', '2027-01-30'), ('Count":2', 'Count":7')):
            with self.subTest(b):
                self.site.save('local', 'prefs', old)
                self.click(lambda: self.site.save('local', 'prefs', old.replace('light', 'dark')))
                later = old.replace('light', 'dark').replace(a, b)
                self.site.save('local', 'prefs', later)
                self.assertEqual(self.rewind()['stopped']['reason'], 'drift')
                self.assertEqual(self.site.kept['local']['prefs'], later)

    def test_a_link_to_another_page_is_not_a_change_because_of_what_loading_saved(self):
        for k in ('fontsLoaded', 'user_country', 'pageview_settings'):
            with self.subTest(k):
                self.site.url, self.site.doc = PAGE, 1
                def go():
                    self.site.url, self.site.doc = 'https://shop.example/about', 2
                    self.site.save('local', k, '1')
                self.assertEqual(self.click(go)['probe']['target']['kind'], 'page')

    def test_sign_in_values_under_plain_names_are_never_recorded(self):
        e = self.click(lambda: (self.site.save('controls', 'Beta', 'on'), self.site.save('local', 'user', '{"name":"Ada","accessToken":"SECRET-9f8"}'),
                                self.site.save('cookies', 'remember_me|x|/', {'value': 'OPAQUE-77aa'}), self.site.save('local', 'key', 'a8F3kL0pQz7YtR2wXv9Bn4Mc6Hd1Js5G')))
        self.assertFalse(any(s in str(e) for s in ('SECRET-9f8', 'OPAQUE-77aa', 'a8F3kL0')))

    def test_a_booking_bid_or_invitation_is_never_shown_as_reversible(self):
        for label, posted in (('Confirm booking', False), ('Place bid', False), ('Confirm', False), ('Confirm', True), ('Invite', True), ('Buy now', True), ('Share', True), ('Complete reservation', False)):
            with self.subTest(label, posted=posted):
                self.reset(rows={'Milk': 'shown'})
                self.site.url, self.site.doc = PAGE, 1
                self.site.clicked = {'tag': 'button', 'submits': posted, 'method': 'post' if posted else '', 'label': label}
                def go():
                    self.site.doc = 2
                    if posted:
                        self.site.save('rows', 'bob pending ' + label, 'shown')
                    else:
                        self.site.url = 'https://shop.example/booking/55/done'
                self.assertEqual(undo.classify(self.click(go)), 'irreversible')

    def test_a_risky_step_a_person_approved_is_never_called_a_page_visit(self):
        for label, expected in (('Confirm', 'irreversible'), ('Next article', 'conditional')):
            with self.subTest(label):
                self.site.url, self.site.doc, self.site.clicked = PAGE, 1, None
                self.click(lambda: None)
                def go():
                    self.site.url, self.site.doc = 'https://shop.example/booking/55/confirmed', 2
                self.site.step = go
                self.agent._dispatch(self.sid, self.agent._runs[self.sid], {'explanation': f'Click {label} to finish the booking' if label == 'Confirm' else 'Click ' + label, 'target': label, 'page_url': PAGE,
                                     'action': {'action': 'left_click', 'coordinate': [5, 5]}}, approved=True, category='unknown', key=label)
                self.assertEqual(undo.classify(self.sessions.effects(self.sid)[-1]), expected)

    def test_the_agent_asks_before_a_booking_or_a_bid(self):
        from autorun import risky_step
        for label in ('Place bid', 'Complete reservation', 'Confirm appointment', 'Book now', 'Request to join', 'Apply now'):
            self.assertTrue(risky_step({'action': 'left_click', 'coordinate': [1, 2]}, 'Click the button', label), label)
        for label in ('Dark', 'Bookmarks', 'Apply filters'):
            self.assertFalse(risky_step({'action': 'left_click', 'coordinate': [1, 2]}, 'Click the button', label), label)

    def test_two_controls_with_one_name_are_not_mixed_up(self):
        self.reset(controls={'Email': 'off', 'Email ~2': 'on', 'Beta': 'off'})
        self.click(lambda: self.site.save('controls', 'Email', 'on'))
        self.site.kept['controls'] = {'Email': 'on', 'Beta': 'off'}   # only the second one is on the page now
        self.site.on_set = lambda s, w: [s.save('controls', k, v) for k, v in w.items()]
        self.assertEqual((self.rewind()['undone'], self.site.kept['controls']['Email']), ([], 'on'))


class Hand:
    """Stands in for the helper that clicks through the site."""
    def __init__(self, act):
        self.act = act

    def restore(self, target, before, current):
        self.asked = before
        self.act()


class PrivacyTest(unittest.TestCase):
    def test_sign_ins_are_never_recorded(self):
        before = {'local': {}, 'cookies': {}}
        after = {'local': {'auth_token': 'a', 'blob': 'eyJhbGciOi', 'theme': 'dark'}, 'cookies': {'sessionid|x|/': {'value': '1'}}}
        self.assertEqual(saved_changes(before, after, {}), {'local': {'theme': [None, 'dark']}, 'cookies': {}})


if __name__ == '__main__':
    unittest.main()
