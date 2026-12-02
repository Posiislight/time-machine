import json
import tempfile
import unittest

import undo
from core import Store
from sessions import Sessions
from recorder import Recorder
from fakes import FakeProbe

PROBE = {'source': 'store', 'target': {}}


class UndoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = Sessions(Store(self.temp.name))
        self.sid = self.engine.create('Undo', {'agent': {'recovery': 'logical', 'state': {}}})
        self.probe = FakeProbe(world={'store:cart:item:paper:qty': 10, 'store:cart:address': 'HQ', 'store:cart:shipping': 'Standard', 'store:cart:total': 454.65},
                               roles={'store:outbox:': 'append_only', 'store:cart:total': 'derived'})
        self.recorder = Recorder(self.engine, {'store': self.probe}, sleep=lambda s: None)
        self.engine_undo = undo.Undo(self.engine, {'store': self.probe}, lambda recipe: None)

    def tearDown(self):
        self.temp.cleanup()

    def record(self, key, world_change, kind='change', depends_on=None):
        eid = self.recorder.begin(self.sid, key, kind, 'Changed ' + key, probe=PROBE, depends_on=depends_on)
        self.probe.world.update(world_change)
        self.recorder.settle(self.sid, eid)
        return eid

    def effects(self):
        return self.engine.state(self.sid)['effects']

    def test_classify_and_tier(self):
        e = {'status': 'completed', 'kind': 'change', 'probe': PROBE, 'source': 'store', 'changed': {'k': 'state'}, 'inverse': 'restore'}
        self.assertEqual((undo.classify(e), undo.tier_of(e)), ('reversible', 'service'))
        self.assertEqual(undo.classify({**e, 'status': 'unknown'}), 'unresolved')
        self.assertEqual(undo.classify({**e, 'kind': 'message'}), 'irreversible')
        self.assertEqual(undo.classify({**e, 'changed': {}}), 'read-only')
        self.assertEqual(undo.classify({**e, 'inverse': 'restore_conditional'}), 'conditional')
        self.assertEqual(undo.classify({**e, 'source': 'page', 'inverse': 'recipe'}), 'conditional')
        self.assertEqual(undo.classify({**e, 'inverse': None}), 'irreversible')
        plain = {'status': 'completed', 'kind': 'change', 'probe': None, 'source': None, 'changed': None, 'inverse': None}
        self.assertEqual((undo.classify(plain), undo.tier_of(plain), undo.tier_of({**plain, 'status': 'pending'})), ('irreversible', 'manual', 'none'))

    def test_derived_keys_do_not_create_edges(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100, 'store:cart:total': 2000})
        ship = self.record('ship', {'store:cart:shipping': 'Next-day', 'store:cart:total': 2100})
        self.assertEqual(undo.edges(self.effects()), [])

    def test_state_overlap_creates_an_edge(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        again = self.record('again', {'store:cart:item:paper:qty': 200})
        self.assertEqual(undo.edges(self.effects()), [(qty, again)])

    def test_declared_dependency_and_child_join_the_closure_newest_first(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        addr = self.record('addr', {'store:cart:address': 'Warehouse B', 'store:outbox:1': 'Address changed'}, depends_on=['qty'])
        order = [e['operation_key'] for e in undo.closure(self.effects(), qty)]
        self.assertEqual(order, ['addr:appended', 'addr', 'qty'])

    def test_store_story_undoes_address_and_qty_keeps_email(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.record('addr', {'store:cart:address': 'Warehouse B', 'store:outbox:1': 'Address changed'}, depends_on=['qty'])
        plan = self.engine_undo.preview(self.sid, qty)
        self.assertFalse(plan['blocked'])
        self.assertEqual(len(plan['kept']), 1)
        with self.assertRaisesRegex(ValueError, 'acknowledge'):
            self.engine_undo.run(self.sid, qty, plan['receipt'], False)
        result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        self.assertEqual(len(result['undone']), 2)
        self.assertEqual(self.probe.world['store:cart:item:paper:qty'], 10)
        self.assertEqual(self.probe.world['store:cart:address'], 'HQ')
        self.assertIn('store:outbox:1', self.probe.world)
        statuses = {e['operation_key']: e['status'] for e in self.effects()}
        self.assertEqual(statuses, {'qty': 'undone', 'addr': 'undone', 'addr:appended': 'completed'})
        self.assertTrue(all(v['tier'] == 'service' and v['result'] == 'match' for v in self.engine.state(self.sid)['verifications']))

    def test_drift_blocks_preview_and_stops_run(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.probe.world['store:cart:item:paper:qty'] = 50
        self.assertTrue(self.engine_undo.preview(self.sid, qty)['blocked'])

    def test_drift_during_the_walk_stops_before_restoring(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        plan = self.engine_undo.preview(self.sid, qty)
        reads = self.probe.read
        def drifting(target):
            snapshot = reads(target)
            if self.probe.reads > 4:   # 2 recording, 2 previews, then the walk's re-read
                snapshot['store:cart:item:paper:qty'] = 50
            return snapshot
        self.probe.read = drifting
        result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        self.assertEqual(result['stopped'], {'effect': qty, 'reason': 'drift'})
        self.assertEqual(self.engine.state(self.sid)['verifications'][-1]['result'], 'drift')
        self.assertIn('undo_drift', [e['kind'] for e in self.engine.state(self.sid)['events']])

    def test_mismatch_stops_and_leaves_completed(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        self.probe.restore = lambda target, before, current: None  # inverse silently does nothing
        plan = self.engine_undo.preview(self.sid, qty)
        result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        self.assertEqual(result['stopped']['reason'], 'mismatch')
        self.assertEqual(self.effects()[0]['status'], 'completed')

    def test_read_failure_after_restore_is_not_marked_undone(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        plan = self.engine_undo.preview(self.sid, qty)
        original = self.probe.restore
        def restore_then_break(*a):
            original(*a); self.probe.fail_reads = 1
        self.probe.restore = restore_then_break
        result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        self.assertEqual(result['stopped']['reason'], 'result_unread')   # the restore ran; its result is unknown
        self.assertEqual(self.effects()[0]['status'], 'completed')
        self.assertEqual(self.engine.state(self.sid)['verifications'][-1]['result'], 'not_checked')

    def test_zero_compared_keys_is_not_checked_and_not_undone(self):
        bump = self.record('bump', {'store:cart:total': 500})   # derived only
        self.record('ship', {'store:cart:shipping': 'Next-day', 'store:cart:total': 600})   # later, outside the set
        plan = self.engine_undo.preview(self.sid, bump)
        result = self.engine_undo.run(self.sid, bump, plan['receipt'], True)
        self.assertEqual(result['undone'], [])
        self.assertEqual(self.engine.state(self.sid)['verifications'][-1]['result'], 'not_checked')
        self.assertEqual(self.effects()[0]['status'], 'completed')

    def test_append_only_dependent_is_kept_not_silently_left(self):
        addr = self.record('addr', {'store:cart:address': 'Warehouse B'})
        note = self.record('note', {'store:outbox:1': 'Address changed'}, depends_on=['addr'])
        plan = self.engine_undo.preview(self.sid, addr)
        self.assertEqual((plan['order'], plan['kept']), ([addr], [note]))
        self.assertEqual(next(r['class'] for r in plan['effects'] if r['id'] == note), 'irreversible')
        with self.assertRaisesRegex(ValueError, 'acknowledge'):
            self.engine_undo.run(self.sid, addr, plan['receipt'], False)
        self.assertEqual(self.engine_undo.run(self.sid, addr, plan['receipt'], True)['undone'], [addr])
        self.assertIn("This action can't be undone", self.engine_undo.preview(self.sid, note)['reasons'])

    def test_derived_key_moved_by_a_later_independent_action_is_not_compared(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100, 'store:cart:total': 2000})
        self.record('ship', {'store:cart:shipping': 'Next-day', 'store:cart:total': 2100})
        world, original = self.probe.world, self.probe.restore
        def recompute(target, before, current):   # the store recomputes its total from the cart
            original(target, before, current)
            world['store:cart:total'] = world['store:cart:item:paper:qty'] * 20 + (100 if world['store:cart:shipping'] == 'Next-day' else 0)
        self.probe.restore = recompute
        plan = self.engine_undo.preview(self.sid, qty)
        result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        self.assertEqual((result['undone'], result['stopped']), ([qty], None))
        v = self.engine.state(self.sid)['verifications'][-1]
        self.assertEqual((v['result'], [d['key'] for d in v['detail']]), ('match', ['store:cart:item:paper:qty']))
        self.assertEqual(self.effects()[0]['status'], 'undone')

    def test_unrelated_world_change_keeps_the_receipt_valid(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        plan = self.engine_undo.preview(self.sid, qty)
        self.assertEqual(plan['effects'][0]['current'], {'store:cart:item:paper:qty': 100})
        self.probe.world['store:cart:item:pens:qty'] = 3   # no effect in the set changed this key
        result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        self.assertEqual(result['undone'], [qty])

    def test_stale_receipt_is_refused(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        plan = self.engine_undo.preview(self.sid, qty)
        self.record('ship', {'store:cart:shipping': 'Next-day'})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.engine_undo.run(self.sid, qty, plan['receipt'], True)

    def test_undo_refuses_undone_and_foreign_effects(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        plan = self.engine_undo.preview(self.sid, qty)
        self.engine_undo.run(self.sid, qty, plan['receipt'], True)
        with self.assertRaisesRegex(ValueError, 'already undone'):
            self.engine_undo.preview(self.sid, qty)
        other = self.engine.create('other', {'agent': {'recovery': 'logical', 'state': {}}})
        with self.assertRaises(ValueError):
            self.engine_undo.preview(other, qty)

    def test_irreversible_target_is_blocked(self):
        sent = self.record('sent', {'store:outbox:1': 'Hello'}, kind='message')
        plan = self.engine_undo.preview(self.sid, sent)
        self.assertTrue(plan['blocked'])
        self.assertIn("This action can't be undone", plan['reasons'])
        with self.assertRaisesRegex(ValueError, 'blocked'):
            self.engine_undo.run(self.sid, sent, plan['receipt'], True)

    def test_page_tier_undo_is_labelled_shown_on_the_page(self):
        key = 'page:shop/cart#row/Paper'
        page = FakeProbe(source='page', world={key: '10'})
        recipe = {'computer': 'c', 'actions': [{'action': 'key', 'text': 'z'}]}
        recorder = Recorder(self.engine, {'page': page}, sleep=lambda s: None)
        eid = recorder.begin(self.sid, 'page-qty', 'change', 'Set paper to 100 on the page', probe={'source': 'page', 'target': {}}, undo=recipe)
        page.world[key] = '100'
        recorder.settle(self.sid, eid)
        ran = []
        def run_recipe(r):
            ran.append(r); page.world[key] = '10'
        engine = undo.Undo(self.engine, {'page': page}, run_recipe)
        plan = engine.preview(self.sid, eid)
        self.assertEqual((plan['effects'][0]['class'], plan['effects'][0]['tier']), ('conditional', 'page'))
        result = engine.run(self.sid, eid, plan['receipt'], True)
        self.assertEqual((result['undone'], ran), ([eid], [recipe]))
        state = self.engine.state(self.sid)
        self.assertEqual((state['verifications'][-1]['tier'], state['verifications'][-1]['result']), ('page', 'match'))
        evidence = json.loads(next(e for e in state['events'] if e['kind'] == 'undone')['detail'])['evidence']
        self.assertTrue(evidence.startswith('Shown on the page'))

    def test_run_all_skips_irreversible_and_reports_stops(self):
        qty = self.record('qty', {'store:cart:item:paper:qty': 100})
        sent = self.record('sent', {'store:outbox:1': 'Hello'}, kind='message')
        self.probe.restore = lambda target, before, current: None
        result = self.engine_undo.run_all(self.sid, self.effects())
        self.assertEqual((result['undone'], result['kept'], result['stopped']), ([], [sent], {'effect': qty, 'reason': 'mismatch'}))


if __name__ == '__main__':
    unittest.main()
