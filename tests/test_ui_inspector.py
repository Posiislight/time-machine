"""The inspector offers to roll forward from any step at or after one a rollback undid."""
import json, shutil, subprocess, unittest
from pathlib import Path

INSPECTOR = (Path(__file__).resolve().parent.parent / 'static' / 'ui' / 'screens' / 'inspector.js').as_uri()


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class RollForwardOffer(unittest.TestCase):
    def offer(self, statuses, index):
        effects = [{'id': f'e{i + 1}', 'status': s} for i, s in enumerate(statuses)]
        script = f'import({json.dumps(INSPECTOR)}).then(m => console.log(JSON.stringify(m.rollForwardOffer({json.dumps(effects)}, {index}))))'
        out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_a_later_step_puts_back_the_undone_steps_before_it(self):
        self.assertEqual(self.offer(['completed', 'undone', 'undone', 'completed'], 3),
                         {'ids': ['e2', 'e3'], 'label': 'Roll forward: put back #02 and #03'})

    def test_an_undone_step_puts_back_only_itself(self):
        self.assertEqual(self.offer(['undone', 'undone'], 1), {'ids': ['e2'], 'label': 'Put back #02 (roll forward)'})

    def test_many_undone_steps_are_counted(self):
        self.assertEqual(self.offer(['undone', 'undone', 'undone', 'completed'], 3)['label'], 'Roll forward: put back 3 steps')

    def test_nothing_to_offer_before_the_first_undone_step(self):
        self.assertIsNone(self.offer(['completed', 'undone'], 0))


if __name__ == '__main__':
    unittest.main()
