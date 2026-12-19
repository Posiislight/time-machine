"""Where a live task starts: the address it names, else the connected shop, so plain-words tasks can be undone."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from autorun import target_from

ROOT = Path(__file__).resolve().parents[1]
SHOP = 'https://admin.shopify.com/store/my-shop/products'


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class TaskTargetTests(unittest.TestCase):
    def targets(self, tasks, shop=SHOP):
        source = (ROOT / 'static/ui/task_target.js').read_text(encoding='utf-8').replace('export ', '')
        script = source + f'\nconsole.log(JSON.stringify({json.dumps(tasks)}.map(t => taskTarget(t, {json.dumps(shop)}))));'
        out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_plain_words_go_to_the_connected_shop(self):
        tasks = ['make the burr grinder 5 dollars cheaper', 'Set the kettle to 79.50.Then save', 'Email-style text: bob@gmail.com', 'e.g. rename it']
        self.assertEqual(self.targets(tasks), [SHOP] * 4)

    def test_a_named_address_wins(self):
        tasks = ['Open https://en.wikipedia.org/wiki/Coffee, and read it', 'Open example.com and read the heading.', 'Look at WWW.Example.org/a?b=1.', f'Open {SHOP} and go']
        found = self.targets(tasks)
        self.assertEqual(found, ['https://en.wikipedia.org/wiki/Coffee', 'https://example.com', 'https://WWW.Example.org/a?b=1', SHOP])
        self.assertEqual([target_from(u)['url'] for u in found], found)   # the server binds the session to exactly this address

    def test_without_a_shop_a_plain_task_has_no_target(self):
        self.assertEqual(self.targets(['make it cheaper', 'open example.com'], None), [None, 'https://example.com'])


if __name__ == '__main__':
    unittest.main()
