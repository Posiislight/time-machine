import json
import os
import unittest

import page_probe
import probes

FIXTURE = os.path.join(os.path.dirname(__file__), 'fixtures_ui_tree.json')
URL = 'https://store.example.com/shop/cart'


def tree():
    with open(FIXTURE, encoding='utf-8') as f:
        return json.load(f)


class FakeLive:
    def __init__(self, response):
        self.response, self.calls = response, []

    def action(self, cid, action):
        self.calls.append((cid, action))
        return self.response


class PageProbeTest(unittest.TestCase):
    def test_parse_finds_matching_rows(self):
        out = page_probe.parse(tree(), {'url': URL, 'match': {'role': 'row', 'name_contains': 'Copy paper'}})
        self.assertEqual(len(out), 1)
        (key, value), = out.items()
        self.assertTrue(key.startswith('page:store.example.com/shop/cart#row/'))
        self.assertIn('10', value)

    def test_role_falls_back_to_android_class(self):
        out = page_probe.parse(tree(), {'url': URL, 'match': {'role': 'CheckBox'}})
        self.assertEqual(out, {'page:store.example.com/shop/cart#checkbox/Express shipping': 'checked'})

    def test_duplicate_names_get_distinct_keys(self):
        t = {'url': URL, 'elements': [{'text': 'Item', 'role': 'row'}, {'text': 'Item', 'role': 'row'}]}
        self.assertEqual(len(page_probe.parse(t, {'url': URL, 'match': {'role': 'row'}})), 2)

    def test_wrong_page_is_refused_without_navigation(self):
        live = FakeLive(tree())
        probe = page_probe.PageProbe(live=live)
        with self.assertRaisesRegex(ValueError, 'The computer is not showing https://other.example.com/'):
            probe.read({'computer': 'c1', 'url': 'https://other.example.com/', 'match': {'role': 'row'}})
        self.assertEqual([a['action'] for _, a in live.calls], ['ui_tree'])

    def test_unknown_page_url_is_refused(self):
        live = FakeLive({'elements': [{'text': 'Copy paper', 'role': 'row'}]})
        with self.assertRaisesRegex(ValueError, 'which page'):
            page_probe.PageProbe(live=live).read({'computer': 'c1', 'url': URL, 'match': {'role': 'row'}})

    def test_read_uses_the_computer_and_matches(self):
        live = FakeLive(tree())
        out = page_probe.PageProbe(live=live).read({'computer': 'c1', 'url': URL, 'match': {'role': 'row'}})
        self.assertEqual(len(out), 2)
        self.assertEqual(live.calls[0][0], 'c1')

    def test_missing_target_fields_are_refused(self):
        with self.assertRaises(ValueError):
            page_probe.PageProbe(live=FakeLive(tree())).read({'url': URL})

    def test_restore_returns_none(self):
        self.assertIsNone(page_probe.PageProbe(live=FakeLive({})).restore({}, {'a': 1}, {'a': 2}))

    def test_registry_always_includes_page(self):
        self.assertIsInstance(probes.registry()['page'], page_probe.PageProbe)
        self.assertEqual(probes.SOURCE_TIER['page'], 'page')


if __name__ == '__main__':
    unittest.main()
