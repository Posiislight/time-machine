import unittest
import unittest.mock

import probes
from fakes import FakeProbe


class ProbeCoreTests(unittest.TestCase):
    def test_changed_keys_include_added_and_removed(self):
        self.assertEqual(probes.changed_keys({'a': 1, 'b': 2}, {'a': 1, 'b': 3, 'c': 4}), ['b', 'c'])
        self.assertEqual(probes.changed_keys({'a': 1}, {}), ['a'])

    def test_snapshot_over_200_keys_is_refused(self):
        with self.assertRaisesRegex(ValueError, '200'):
            probes.check_size({str(i): i for i in range(201)})

    def test_snapshot_over_256kb_is_refused(self):
        with self.assertRaisesRegex(ValueError, '256'):
            probes.check_size({'a': 'x' * 260_000})

    def test_evidence_labels_never_say_verified_for_page(self):
        detail = [{'key': 'k', 'expected': 1, 'actual': 1, 'ok': True}]
        self.assertEqual(probes.evidence('store', detail), 'Confirmed by Northwind Supply: 1 of 1 values match')
        self.assertEqual(probes.evidence('page', detail), 'Shown on the page: 1 of 1 values match')

    def test_observed_lists_three_keys_then_count(self):
        before = {f'k{i}': i for i in range(5)}
        after = {f'k{i}': i + 1 for i in range(5)}
        self.assertEqual(probes.observed('store', ['k0'], before, after), 'Confirmed by Northwind Supply: k0 0 → 1')
        self.assertTrue(probes.observed('store', sorted(before), before, after).endswith(' and 2 more'))

    def test_matches_compares_key_by_key(self):
        got = probes.ProbeAdapter().matches({'a': 1, 'b': 2}, {'a': 1, 'b': 3}, ['a', 'b'])
        self.assertEqual([d['ok'] for d in got], [True, False])
        self.assertEqual(got[1], {'key': 'b', 'expected': 2, 'actual': 3, 'ok': False})

    def test_fake_probe_restores_and_fails_on_demand(self):
        p = FakeProbe(world={'store:a': 1}, fail_reads=1)
        with self.assertRaises(OSError): p.read({})
        p.world['store:a'] = 2
        p.restore({}, {'store:a': 1}, p.read({}))
        self.assertEqual(p.read({}), {'store:a': 1})

    def test_fake_probe_roles_longest_prefix_and_conditional(self):
        p = FakeProbe(roles={'store:cart': 'state', 'store:cart:total': 'derived'}, conditional=True)
        self.assertEqual(p.role('store:cart:total', 1, 2), 'derived')
        self.assertEqual(p.role('other', 1, 2), 'state')
        self.assertEqual(p.reversibility({}, {}), 'conditional')

    def test_registry_has_only_page_without_service_settings(self):
        with unittest.mock.patch.dict('os.environ', {'STORE_URL': '', 'STORE_ADMIN_TOKEN': '', 'SHOPIFY_STORE': ''}):   # a local .env must not leak in
            self.assertEqual(set(probes.registry()), {'page'})


if __name__ == '__main__':
    unittest.main()
