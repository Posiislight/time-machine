import tempfile
import unittest

from chat import Chat
from core import Store


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.chat = Chat(self.store)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_validation(self):
        for role, text in (('bogus', 'hi'), ('user', ''), ('user', '   '), ('user', 'x' * 4001), ('user', 5)):
            with self.assertRaises(ValueError):
                self.chat.add('s', role, text)
        self.assertTrue(self.chat.add('s', 'user', 'x' * 4000))

    def test_list_is_oldest_first_and_limited(self):
        for i in range(5):
            self.chat.add('s', 'user' if i % 2 == 0 else 'agent', f'm{i}')
        self.chat.add('other', 'user', 'elsewhere')
        self.assertEqual([m['text'] for m in self.chat.list('s')], ['m0', 'm1', 'm2', 'm3', 'm4'])
        self.assertEqual([m['text'] for m in self.chat.list('s', limit=2)], ['m3', 'm4'])

    def test_pending_instructions_then_delivered(self):
        self.chat.add('s', 'user', 'first')
        self.chat.add('s', 'agent', 'reply')
        self.chat.add('s', 'user', 'second')
        self.assertEqual(self.chat.pending_instructions('s'), ['first', 'second'])
        self.chat.mark_delivered('s')
        self.assertEqual(self.chat.pending_instructions('s'), [])
        self.chat.add('s', 'user', 'third')
        self.assertEqual(self.chat.pending_instructions('s'), ['third'])


if __name__ == '__main__':
    unittest.main()
