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


if __name__ == '__main__':
    unittest.main()
