import tempfile
import unittest

from core import Store
from observed import ObservedStore


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class ObservedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.o = ObservedStore(Store(self.temp.name), clock=self.clock)

    def tearDown(self):
        self.temp.cleanup()

    def test_reuse_within_ttl(self):
        self.o.put('maritime', 'file:/data/a', {'file:/data/a': 'hello'}, 'maritime', 'reported')
        self.clock.t += 10
        self.assertEqual(self.o.get('maritime', 'file:/data/a', 30), {'file:/data/a': 'hello'})

    def test_too_old_is_not_reused(self):
        self.o.put('maritime', 'r', {'k': 1}, 'maritime', 'service')
        self.clock.t += 31
        self.assertIsNone(self.o.get('maritime', 'r', 30))

    def test_invalidated_is_not_reused(self):
        self.o.put('maritime', 'r', {'k': 1}, 'maritime', 'service')
        self.o.invalidate('maritime', ['r'])
        self.assertIsNone(self.o.get('maritime', 'r', 30))
        self.assertIsNone(self.o.latest('maritime', 'r'))

    def test_page_and_screen_are_never_reused(self):
        self.o.put('s', 'r', {'k': 1}, 'page', 'page')
        self.assertIsNone(self.o.get('s', 'r', 30, min_quality='page'))

    def test_quality_floor(self):
        self.o.put('s', 'r', {'k': 1}, 's', 'reported')
        self.assertIsNone(self.o.get('s', 'r', 30, min_quality='service'))

    def test_values_keep_full_length_but_nested_secrets_are_redacted(self):
        big = 'x' * 50_000
        self.o.put('s', 'file:/data/key.txt', {'file:/data/key.txt': big, 'meta': {'token': 't'}}, 's', 'reported')
        got = self.o.get('s', 'file:/data/key.txt', 30)
        self.assertEqual(got['file:/data/key.txt'], big)
        self.assertEqual(got['meta'], {'token': '[redacted]'})

    def test_latest_reports_age_and_quality(self):
        self.o.put('s', 'r', {'k': 1}, 's', 'reported')
        self.clock.t += 100
        self.assertEqual(self.o.latest('s', 'r'), {'values': {'k': 1}, 'age': 100.0, 'quality': 'reported'})


if __name__ == '__main__':
    unittest.main()
