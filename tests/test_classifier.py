import unittest

import classifier

NATIVE = {'maritime': {
    'read_file': {'category': 'read'},
    'write_file': {'category': 'update', 'resources': lambda a: ['file:' + a['path']]},
    'android': {'category': lambda a: 'read' if a.get('action') == 'ui_tree' else 'unknown'}}}


class ClassifierTests(unittest.TestCase):
    def test_native_table_wins(self):
        c = classifier.classify('maritime', 'write_file', {'path': '/data/a'}, native=NATIVE)
        self.assertEqual(c, {'category': 'update', 'confidence': 'native', 'resources': ['file:/data/a'], 'pattern_id': None})

    def test_native_category_can_depend_on_args(self):
        self.assertEqual(classifier.classify('maritime', 'android', {'action': 'ui_tree'}, native=NATIVE)['category'], 'read')
        self.assertEqual(classifier.classify('maritime', 'android', {'action': 'open_app'}, native=NATIVE)['category'], 'unknown')

    def test_pattern_used_when_no_native_entry(self):
        c = classifier.classify('crm', 'update_deal', {}, pattern={'category': 'update', 'id': 'p1'})
        self.assertEqual((c['category'], c['confidence'], c['pattern_id']), ('update', 'pattern', 'p1'))

    def test_untrusted_read_only_hint_is_unknown(self):
        meta = {'annotations': {'readOnlyHint': True}}
        self.assertEqual(classifier.classify('crm', 'list_deals', {}, meta)['category'], 'unknown')

    def test_trusted_read_only_hint_is_read(self):
        meta = {'annotations': {'readOnlyHint': True}}
        c = classifier.classify('crm', 'list_deals', {}, meta, trusted=('crm',))
        self.assertEqual((c['category'], c['confidence']), ('read', 'hinted'))

    def test_hints_only_raise_caution(self):
        ro = {'annotations': {'readOnlyHint': True}}
        self.assertEqual(classifier.classify('crm', 'send_email', {}, ro, trusted=('crm',))['category'], 'send')
        self.assertEqual(classifier.classify('crm', 'delete_contact', {})['category'], 'delete')
        self.assertEqual(classifier.classify('crm', 'get_thing', {}, {'annotations': {'destructiveHint': True}})['category'], 'delete')
        self.assertEqual(classifier.classify('crm', 'refund_payment', {}, ro, trusted=('crm',))['category'], 'financial')

    def test_names_are_matched_word_by_word(self):
        """Architecture P1-1: substring matching held reads as sends and let spending tools through."""
        c = lambda tool: classifier.classify('crm', tool, {})['category']
        for read in ('list_messages', 'get_message', 'read_email', 'search_emails', 'get_payment_status', 'list_transfers', 'listOrders'):
            self.assertEqual(c(read), 'unknown', read)   # recorded, not held; only a trusted readOnlyHint makes it 'read'
        for tool in ('place_order', 'checkout_cart', 'buy_item', 'submit_order', 'book_flight', 'payInvoice', 'transfer_funds', 'refund'):
            self.assertEqual(c(tool), 'financial', tool)
        for tool in ('send_email', 'post_tweet', 'reply_to_thread', 'forward_message'):
            self.assertEqual(c(tool), 'send', tool)
        for tool in ('drop_table', 'delete_contact', 'purge_cache'):
            self.assertEqual(c(tool), 'delete', tool)
        for tool in ('archive_message', 'label_message', 'transfer_file', 'discard_draft', 'execute_sql'):
            self.assertEqual(c(tool), 'unknown', tool)
        self.assertEqual(c('share_document'), 'publish')

    def test_read_verb_still_obeys_a_destructive_annotation(self):
        self.assertEqual(classifier.classify('crm', 'get_and_clear', {}, {'annotations': {'destructiveHint': True}})['category'], 'delete')

    def test_nothing_known_is_unknown(self):
        self.assertEqual(classifier.classify('crm', 'frobnicate', {}), {'category': 'unknown', 'confidence': 'unknown', 'resources': [], 'pattern_id': None})


if __name__ == '__main__':
    unittest.main()
