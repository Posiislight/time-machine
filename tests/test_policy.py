import unittest

import policy


def act(category, args_hash='h', resources=(), args=None, channel='mcp', server='s', tool='t'):
    return {'category': category, 'args_hash': args_hash, 'resources': list(resources), 'args': args or {},
            'channel': channel, 'server': server, 'tool': tool}


def eff(status, category, args_hash='x', resources=(), server='s', tool='t', args_redacted=None):
    return {'id': args_hash + status, 'status': status, 'category': category, 'args_hash': args_hash,
            'resources': list(resources), 'server': server, 'tool': tool, 'args_redacted': args_redacted or {}}


class PolicyTests(unittest.TestCase):
    def test_read_is_allowed(self):
        self.assertEqual(policy.decide(act('read'), [])['decision'], 'allow')

    def test_unresolved_first(self):
        d = policy.decide(act('update', resources=['file:a']), [eff('pending', 'update', resources=['file:a'])])
        self.assertEqual(d['decision'], 'require_approval')
        self.assertIn('uncertain', d['reason'])

    def test_duplicate_irreversible_needs_approval_but_reversible_does_not(self):
        self.assertEqual(policy.decide(act('send', 'h'), [eff('completed', 'send', 'h')])['decision'], 'require_approval')
        self.assertIn('already happened', policy.decide(act('send', 'h'), [eff('completed', 'send', 'h')])['reason'])
        self.assertEqual(policy.decide(act('update', 'h'), [eff('completed', 'update', 'h')])['decision'], 'allow')

    def test_approval_skips_approval_rules_but_still_stages(self):
        d = policy.decide(act('send', 'h'), [eff('completed', 'send', 'h')], approved=True)
        self.assertEqual((d['decision'], d['seconds']), ('stage', 20))

    def test_financial_always_asks_until_approved(self):
        self.assertEqual(policy.decide(act('financial'), [])['decision'], 'require_approval')
        self.assertEqual(policy.decide(act('financial'), [], approved=True)['decision'], 'allow')

    def test_spend_cap_refuses_even_when_approved(self):
        spent = [eff('completed', 'financial', 'p1', args_redacted={'amount': 80})]
        d = policy.decide(act('financial', 'p2', args={'amount': 30}), spent, {'spend_cap': 100}, approved=True)
        self.assertEqual(d['decision'], 'refuse')

    def test_spend_cap_without_amount_says_it_cannot_check(self):
        d = policy.decide(act('financial'), [], {'spend_cap': 100})
        self.assertIn("can't be checked", d['reason'])

    def test_spend_cap_counts_numeric_string_amounts(self):
        spent = [eff('completed', 'financial', 'p1', args_redacted={'amount': '80'})]
        d = policy.decide(act('financial', 'p2', args={'amount': '30'}), spent, {'spend_cap': 100}, approved=True)
        self.assertEqual(d['decision'], 'refuse')

    def test_non_numeric_string_amount_says_it_cannot_check(self):
        d = policy.decide(act('financial', args={'amount': 'lots'}), [], {'spend_cap': 100})
        self.assertEqual(d['decision'], 'require_approval')
        self.assertIn("can't be checked", d['reason'])

    def test_send_limit(self):
        d = policy.decide(act('send', 'new'), [eff('completed', 'send', 'old')], {'max_sends': 1})
        self.assertEqual(d['decision'], 'require_approval')
        self.assertIn('limit', d['reason'])

    def test_unknown_is_allowed_and_flagged_once(self):
        self.assertTrue(policy.decide(act('unknown'), [])['flag'])
        self.assertFalse(policy.decide(act('unknown', 'h2'), [eff('completed', 'unknown', 'h1')])['flag'])

    def test_recovery_may_not_send_or_pay(self):
        self.assertEqual(policy.decide(act('send', channel='recovery'), [])['decision'], 'refuse')
        self.assertEqual(policy.decide(act('financial', channel='recovery'), [])['decision'], 'refuse')


if __name__ == '__main__':
    unittest.main()
