import unittest

import templates

SCHEMA = {'type': 'object', 'properties': {'id': {'type': 'string'}, 'mode': {'enum': ['soft', 'hard']}}, 'required': ['id']}
EFFECT = {'args_redacted': {'name': 'Ada', 'secret': '[redacted]'}, 'response': {'id': 'c9', 'items': [{'id': 'i1'}]},
          'before': {'msg:1:labels': ['INBOX', 'TM']}, 'after': {'msg:1:labels': ['TM', 'ARCHIVE']}}


class TemplateTests(unittest.TestCase):
    def test_refs_and_enums_are_valid(self):
        self.assertEqual(templates.validate({'id': '{{response.id}}', 'mode': 'soft'}, SCHEMA), [])

    def test_literals_are_rejected(self):
        problems = templates.validate({'id': 'c9'}, SCHEMA)
        self.assertTrue(any('not recorded' in p for p in problems))
        self.assertTrue(templates.validate({'id': '{{response.id}}', 'mode': 3}, SCHEMA))

    def test_unknown_and_missing_arguments(self):
        self.assertTrue(any('Unknown argument' in p for p in templates.validate({'id': '{{response.id}}', 'x': '{{args.name}}'}, SCHEMA)))
        self.assertTrue(any('Missing required' in p for p in templates.validate({'mode': 'soft'}, SCHEMA)))

    def test_render_paths_keys_and_sets(self):
        ctx = templates.context(EFFECT)
        out = templates.render({'id': '{{response.items.0.id}}', 'add': '{{removed}}', 'remove': '{{added}}',
                                'labels': '{{before.msg:1:labels}}'}, ctx)
        self.assertEqual(out, {'id': 'i1', 'add': ['INBOX'], 'remove': ['ARCHIVE'], 'labels': ['INBOX', 'TM']})

    def test_missing_value_cannot_be_rendered(self):
        with self.assertRaisesRegex(ValueError, 'missing'):
            templates.render({'id': '{{response.nope}}'}, templates.context(EFFECT))

    def test_redacted_value_cannot_be_rendered(self):
        with self.assertRaisesRegex(ValueError, 'redacted'):
            templates.render({'s': '{{args.secret}}'}, templates.context(EFFECT))


if __name__ == '__main__':
    unittest.main()
