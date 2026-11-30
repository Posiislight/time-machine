import unittest

import outcomes as o


class OutcomeTests(unittest.TestCase):
    def test_confirmed_needs_service_match(self):
        self.assertEqual(o.from_check('match', 'service', 2), o.CONFIRMED)
        self.assertEqual(o.from_check('match', 'page', 2), o.REPORTED)
        self.assertEqual(o.from_check('match', 'service', 0), o.UNCERTAIN)
        self.assertEqual(o.from_check('not_checked', 'service', 0), o.UNCERTAIN)

    def test_drift_and_mismatch(self):
        self.assertEqual(o.from_check('drift', 'service', 1), o.CONFLICT)
        self.assertEqual(o.from_check('mismatch', 'service', 1), o.FAILED)

    def test_run_state(self):
        self.assertIsNone(o.run_state([]))
        self.assertEqual(o.run_state([o.CONFIRMED, o.CONFIRMED]), o.CONFIRMED)
        self.assertEqual(o.run_state([o.CONFIRMED, o.REPORTED]), o.REPORTED)
        self.assertEqual(o.run_state([o.CONFIRMED, o.IRREVERSIBLE]), o.PARTIAL)
        self.assertEqual(o.run_state([o.CONFIRMED], not_run=1), o.PARTIAL)
        self.assertEqual(o.run_state([o.CONFLICT, o.FAILED]), o.FAILED)
        self.assertEqual(o.run_state([o.IRREVERSIBLE]), o.IRREVERSIBLE)

    def test_exact_spellings(self):
        self.assertEqual(o.SEVERITY, ('Failed', 'Conflict detected', 'Uncertain', 'Partially restored', 'Unsupported',
                                      'Irreversible', 'Reported successful', 'Confirmed restored'))


if __name__ == '__main__':
    unittest.main()
