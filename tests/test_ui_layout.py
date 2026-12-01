"""The workspace panel sizes: dragging is clamped to sensible limits and dragging far past the minimum retracts a panel."""
import json, shutil, subprocess, unittest
from pathlib import Path

SPLITTER = (Path(__file__).resolve().parent.parent / 'static' / 'ui' / 'splitter.js').as_uri()


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class Layout(unittest.TestCase):
    def resolve(self, *args):
        script = f'import({json.dumps(SPLITTER)}).then(m => console.log(JSON.stringify(m.resolveSize(...{json.dumps(args)}))))'
        out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_size_is_kept_between_the_limits(self):
        self.assertEqual(self.resolve('hist', 350, 900), {'size': 350, 'collapsed': False})
        self.assertEqual(self.resolve('hist', 2000, 900), {'size': 520, 'collapsed': False})
        self.assertEqual(self.resolve('hist', 200, 900), {'size': 260, 'collapsed': False})

    def test_window_room_wins_over_the_panel_maximum_but_never_goes_below_the_minimum(self):
        self.assertEqual(self.resolve('insp', 600, 400)['size'], 400)
        self.assertEqual(self.resolve('insp', 600, 100)['size'], 300)

    def test_dragging_well_past_the_minimum_retracts_the_panel(self):
        self.assertTrue(self.resolve('hist', 100, 900)['collapsed'])
        self.assertTrue(self.resolve('tl', 30, 900)['collapsed'])
        self.assertFalse(self.resolve('chat', 0, 900)['collapsed'])   # the agent activity box only shrinks

    def test_the_timeline_graph_is_cropped_then_shrunk_so_the_main_line_stays_in_view(self):
        script = f'import({json.dumps(SPLITTER.replace("splitter.js", "components.js"))}).then(m => console.log(JSON.stringify([200, 140, 61].map(r => m.fitHeight(r, 168, 122)))))'
        out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(json.loads(out.stdout), [{'view': 168, 'scale': 1}, {'view': 140, 'scale': 1}, {'view': 122, 'scale': 0.5}])


if __name__ == '__main__':
    unittest.main()
