import re, unittest
from pathlib import Path

BAD = re.compile(r'innerHTML|outerHTML|insertAdjacentHTML|\beval\(|document\.write')
ROOT = Path(__file__).resolve().parent.parent / 'static' / 'ui'


class UiAssets(unittest.TestCase):
    def test_no_unsafe_dom_apis(self):
        files = [p for p in ROOT.rglob('*.js')]
        self.assertTrue(files)
        for p in files:
            for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
                if p.name == 'dom.js' and 'throw' in line:
                    continue
                self.assertIsNone(BAD.search(line), f'{p.name}:{n}: {line.strip()}')


    def test_timeline_marks_explain_the_five_undo_states_in_plain_words(self):
        source = (ROOT / 'components.js').read_text(encoding='utf-8')
        table = source[source.index('export const UNDO_MARKS'):source.index('export function nodeKind')]
        expected = {'reversible': ('Can be undone', 'var(--ok)'), 'read-only': ('Nothing to undo', 'var(--tx-3)'), 'conditional': ('Maybe', 'var(--warn)'),
                    'irreversible': ('Cannot be undone', 'var(--bad)'), 'undone': ('Already undone', 'var(--ok)')}
        shapes = set()
        for key, (label, color) in expected.items():
            row = re.search(r"'?" + key + r"'?: \{ label: '([^']+)', color: '([^']+)', shape: '([^']+)'", table)
            self.assertIsNotNone(row, key)
            self.assertEqual((row.group(1), row.group(2)), (label, color))
            shapes.add(row.group(3))
        self.assertEqual(len(shapes), 5)   # colour is never the only signal: every state has its own shape
        self.assertIn('YOU ARE HERE', source)
        self.assertIn('NOW · you are here', source)


if __name__ == '__main__':
    unittest.main()
