import copy
import tempfile
import threading
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from flashsale import FlashSale, clock, ops, scenario, views
from flashsale.rewind import StalePreview, reverse_dependency_order
from flashsale.world import BranchLocked, OperationConflict, SEED


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fs = FlashSale(self.temp.name, agent_pace=0, rewind_pace=0)
        self.w = self.fs.w

    def tearDown(self):
        self.temp.cleanup()

    def disaster(self):
        self.fs.agent_start(0)
        self.branch = self.w.branches()[0]['id']
        self.cp0 = self.w.checkpoints()[0]['id']

    def agent_mutations(self, branch=None):
        return [e for e in self.w.events(branch or self.branch) if e['kind'] == 'mutation' and e['actor_type'] == 'agent']

    def rewind(self, checkpoint=None, **kw):
        plan = self.fs.rewind_preview(self.branch, checkpoint or self.cp0)
        return self.fs.rewind_start(self.branch, checkpoint or self.cp0, plan['receipt'], **kw)


class OperationTests(unittest.TestCase):
    def test_inverse_of_set_restores_the_recorded_previous_value(self):
        docs = {'a/b/c': {'x': 1}}
        op = ops.normalise(docs, ops.set_('a/b/c', 'x', 2))
        ops.apply(docs, op)
        inverse = ops.invert(op)
        self.assertEqual(ops.check_inverse(docs, inverse), ('ok', ''))
        ops.apply(docs, inverse)
        self.assertEqual(docs['a/b/c']['x'], 1)

    def test_inverse_of_increment_is_the_opposite_delta_and_keeps_other_changes(self):
        docs = {'w': {'available': 200}}
        op = ops.incr('w', 'available', -150)
        ops.apply(docs, op)
        ops.apply(docs, ops.incr('w', 'available', -5))       # someone else
        ops.apply(docs, ops.invert(op))
        self.assertEqual(docs['w']['available'], 195)

    def test_created_documents_are_voided_never_deleted(self):
        docs = {}
        op = ops.create('po/1', {'status': 'draft'}, void_to='voided', allow=['draft'])
        ops.apply(docs, op)
        inverse = ops.invert(op)
        ops.apply(docs, inverse)
        self.assertEqual(docs['po/1']['status'], 'voided')
        self.assertEqual(ops.check_inverse(docs, inverse)[0], 'noop')   # idempotent

    def test_conflict_and_irreversible_detection(self):
        docs = {'d': {'status': 'delivered', 'pct': 30}}
        job = {'op': 'set', 'path': 'd', 'field': 'status', 'value': 'cancelled', 'expect': 'pending', 'allow': ['pending'], 'irreversible_if': ['delivered']}
        self.assertEqual(ops.check_inverse(docs, job)[0], 'irreversible')
        pct = {'op': 'set', 'path': 'd', 'field': 'pct', 'value': 0, 'expect': 50, 'allow': [50]}
        self.assertEqual(ops.check_inverse(docs, pct)[0], 'conflict')
        self.assertEqual(ops.check_forward({'w': {'available': 3}}, ops.incr('w', 'available', -4))[0], 'conflict')

    def test_dependency_order_reverses_dependents_first(self):
        events = [{'id': 'a', 'seq': 1, 'depends_on': []}, {'id': 'b', 'seq': 2, 'depends_on': ['a']}, {'id': 'c', 'seq': 3, 'depends_on': []},
                  {'id': 'd', 'seq': 4, 'depends_on': ['b']}]
        order = [e['id'] for e in reverse_dependency_order(events)]
        self.assertEqual(order, ['d', 'c', 'b', 'a'])


class ClockTests(unittest.TestCase):
    def test_tomorrow_nine_eastern_from_the_virtual_clock(self):
        self.assertEqual(clock.to_eastern(clock.tomorrow_nine_et(clock.START_UTC.isoformat())), '2026-11-27T09:00:00-05:00')

    def test_daylight_saving_matches_the_iana_rules(self):
        ny = ZoneInfo('America/New_York')
        for iso in ('2026-03-08T06:59:00+00:00', '2026-03-08T07:00:00+00:00', '2026-11-01T05:59:00+00:00', '2026-11-01T06:00:00+00:00', '2026-07-01T12:00:00+00:00'):
            self.assertEqual(datetime.fromisoformat(clock.to_eastern(iso)).utcoffset(), datetime.fromisoformat(iso).astimezone(ny).utcoffset(), iso)

    def test_evening_utc_is_still_the_same_eastern_day(self):
        # 03:00 UTC on the 28th is 10 PM on the 27th in New York, so "tomorrow" is the 28th.
        self.assertTrue(clock.to_eastern(clock.tomorrow_nine_et('2026-11-28T03:00:00+00:00')).startswith('2026-11-28T09:00'))


class DisasterTests(Base):
    def test_exactly_17_persisted_mutations_across_five_applications_change_real_state(self):
        self.disaster()
        mutations = self.agent_mutations()
        self.assertEqual([e['number'] for e in mutations], list(range(1, 18)))
        counts = {}
        for e in mutations:
            counts[e['app']] = counts.get(e['app'], 0) + 1
            self.assertTrue(e['changes'], e['label'])
            self.assertTrue(e['inverse']['ops'])
            self.assertTrue(e['checkpoint_id'])
        self.assertEqual(counts, {'storefront': 5, 'inventory': 3, 'fulfilment': 3, 'marketing': 4, 'procurement': 2})
        d = self.w.docs()
        promo = views.promotion(d)
        self.assertEqual((promo['sku'], promo['effective_pct'], promo['promo_price']), ('SONY-XM4-BLK', 55.0, 112.5))
        self.assertEqual(views.inventory(d)['reserved_units'], 400)
        self.assertEqual(views.inventory(d)['available_units'], 95)
        self.assertEqual(views.inventory(d)['allocation_limit'], 400)
        self.assertEqual(views.fulfilment(d)['subsidy_per_order'], 46.5)
        self.assertEqual(views.marketing(d)['audience'], 12000)
        self.assertEqual(views.marketing(d)['pending_jobs'], 1)
        self.assertEqual(views.marketing(d)['delivered_messages'], 0)
        self.assertEqual(views.procurement(d)['active_quantity'], 400)

    def test_human_change_is_independent_and_recorded(self):
        self.disaster()
        human = [e for e in self.w.events() if e['actor_type'] == 'human']
        self.assertEqual(len(human), 1)
        self.assertIsNone(human[0]['execution_id'])
        self.assertIsNone(human[0]['branch_id'])
        self.assertEqual((human[0]['meta']['previous_available'], human[0]['meta']['updated_available']), (50, 45))

    def test_every_run_is_identical(self):
        self.disaster()
        first = [(e['id'], e['label'], e['at'], e['changes']) for e in self.w.events()]
        self.fs.reset()
        self.disaster()
        self.assertEqual(first, [(e['id'], e['label'], e['at'], e['changes']) for e in self.w.events()])

    def test_checkpoints_are_created_at_boundaries(self):
        self.disaster()
        cps = self.fs.checkpoints()
        self.assertEqual([c['actions_after'] for c in cps], [17, 12, 9, 6, 2, 0])

    def test_a_second_start_is_refused(self):
        self.disaster()
        with self.assertRaises(ValueError):
            self.fs.agent_start(0)

    def test_a_mutation_cannot_exist_without_its_history_entry(self):
        before = self.w.docs()
        original = self.w.event
        self.w.event = lambda eid: (_ for _ in ()).throw(RuntimeError('ledger unavailable'))
        try:
            with self.assertRaises(RuntimeError):
                self.w.commit(actor_type='agent', actor_id='a', app='storefront', tool='t', label='l', ops_list=[ops.set_(scenario.PROMO, 'discount_pct', 9)])
        finally:
            self.w.event = original
        self.assertEqual(self.w.docs(), before)
        self.assertEqual(self.w.events(), [])


class RewindTests(Base):
    def test_preview_is_derived_from_the_ledger_and_changes_nothing(self):
        self.disaster()
        before = self.w.docs()
        plan = self.fs.rewind_preview(self.branch, self.cp0)
        self.assertEqual(self.w.docs(), before)
        s = plan['summary']
        self.assertEqual((s['eligible_mutations'], len(s['applications']), s['pending_jobs_to_cancel'], s['purchase_orders_to_void'], s['human_changes_preserved'],
                          s['external_communications_delivered']), (17, 5, 1, 1, 1, 0))
        self.assertEqual((s['current_sellable_units'], s['expected_sellable_units']), (95, 495))
        self.assertEqual([x['number'] for x in plan['steps']], list(range(17, 0, -1)))
        self.assertFalse(plan['blocked'])
        self.assertTrue(plan['forecast']['ok'])

    def test_one_rewind_restores_all_five_applications_and_keeps_the_damaged_units(self):
        self.disaster()
        done = self.rewind()
        self.assertEqual(done['status'], 'verified')
        self.assertEqual(done['counts'], {'completed': 14, 'compensated': 3})
        d = self.w.docs()
        wh = {w['id']: w for w in views.inventory(d)['warehouses']}
        self.assertEqual((wh['LAX']['available'], wh['EWR']['available'], wh['EWR']['damaged']), (300, 195, 5))
        self.assertEqual(views.inventory(d)['available_units'], 495)
        self.assertEqual(views.inventory(d)['reserved_units'], 0)
        for path in SEED:
            if path != 'inventory/warehouse/EWR':
                self.assertEqual(d[path], SEED[path], path)
        self.assertEqual(d['marketing/job/JOB-3001']['status'], 'cancelled')
        self.assertEqual(d['procurement/po/PO-1001']['status'], 'voided')
        self.assertEqual(d['marketing/campaign/CMP-2001']['status'], 'discarded')
        self.assertTrue(all(a['ok'] for a in done['verification']['per_app'].values()))
        self.assertEqual(len(done['verification']['per_app']), 5)
        self.assertEqual({e['status'] for e in self.agent_mutations()}, {'undone', 'compensated'})
        self.assertEqual(self.w.branch(self.branch)['status'], 'rewound')
        self.assertEqual(len([e for e in self.w.events() if e['kind'] in ('rollback', 'compensation')]), 17)

    def test_partial_rewind_to_a_later_checkpoint(self):
        self.disaster()
        cp = self.w.checkpoints()[1]['id']      # after the storefront
        done = self.rewind(cp)
        self.assertEqual(done['status'], 'verified')
        self.assertEqual(done['total'], 12)
        self.assertTrue(views.promotion(self.w.docs())['banner_published'])
        self.assertEqual(views.inventory(self.w.docs())['available_units'], 495)

    def test_injected_failure_halts_honestly_and_retry_does_not_repeat_work(self):
        self.disaster()
        halted = self.rewind(inject=[9])
        self.assertEqual(halted['status'], 'halted')
        self.assertEqual(halted['counts']['failed'], 1)
        self.assertIsNone(halted['verification'])
        self.assertEqual(self.w.branch(self.branch)['status'], 'rewinding')
        done = self.fs.rewind_retry(halted['id'])
        self.assertEqual(done['status'], 'verified')
        self.assertEqual(len([e for e in self.w.events() if e['kind'] in ('rollback', 'compensation')]), 17)
        self.assertEqual(next(s for s in done['steps'] if s['number'] == 9)['attempts'], 2)
        self.assertEqual(views.inventory(self.w.docs())['available_units'], 495)

    def test_conflicting_human_change_is_reported_and_never_overwritten(self):
        self.disaster()
        self.w.commit(actor_type='human', actor_id='human:pat', app='storefront', tool='t', label='Manager set 20%', ops_list=[ops.set_(scenario.PROMO, 'discount_pct', 20)])
        plan = self.fs.rewind_preview(self.branch, self.cp0)
        self.assertTrue(plan['blocked'])
        with self.assertRaises(ValueError):
            self.fs.rewind_start(self.branch, self.cp0, plan['receipt'])
        self.assertEqual(self.w.doc(scenario.PROMO)['discount_pct'], 20)
        self.assertEqual(views.inventory(self.w.docs())['reserved_units'], 400)

    def test_conflict_appearing_during_a_rewind_stops_it(self):
        self.disaster()
        halted = self.rewind(inject=[9])
        self.w.commit(actor_type='human', actor_id='human:pat', app='storefront', tool='t', label='Manager set 20%', ops_list=[ops.set_(scenario.PROMO, 'discount_pct', 20)])
        result = self.fs.rewind_retry(halted['id'])
        self.assertEqual(result['status'], 'halted')
        self.assertEqual(result['counts']['conflict'], 1)
        self.assertEqual(self.w.doc(scenario.PROMO)['discount_pct'], 20)

    def test_stale_preview_is_refused(self):
        self.disaster()
        plan = self.fs.rewind_preview(self.branch, self.cp0)
        self.fs.human_damage('LAX', 1)
        with self.assertRaises(StalePreview):
            self.fs.rewind_start(self.branch, self.cp0, plan['receipt'])

    def test_double_confirmation_runs_one_rewind(self):
        self.disaster()
        plan = self.fs.rewind_preview(self.branch, self.cp0)
        results, errors = [], []

        def confirm():
            try:
                results.append(self.fs.rewind_start(self.branch, self.cp0, plan['receipt']))
            except ValueError as error:
                errors.append(str(error))
        threads = [threading.Thread(target=confirm) for _ in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(self.fs.rewinder.rewinds()), 1)
        self.assertEqual(self.fs.rewind_status()['status'], 'verified')
        self.assertEqual(len([e for e in self.w.events() if e['kind'] in ('rollback', 'compensation')]), 17)

    def test_locked_branch_refuses_agent_mutations(self):
        self.disaster()
        self.rewind(inject=[9])
        with self.assertRaises(BranchLocked):
            self.w.commit(actor_type='agent', actor_id='a', app='storefront', tool='t', label='l', branch_id=self.branch,
                          ops_list=[ops.set_(scenario.PROMO, 'discount_pct', 1)])

    def test_interrupted_rewind_resumes_after_restart(self):
        self.disaster()
        halted = self.rewind(inject=[9])
        with self.w.tx() as c:
            c.execute("UPDATE rewinds SET status='running'")
        restarted = FlashSale(self.temp.name, agent_pace=0, rewind_pace=0)
        self.assertEqual(restarted.rewind_status()['status'], 'halted')
        self.assertEqual(restarted.rewind_retry(halted['id'])['status'], 'verified')

    def test_delivered_messages_are_retained_not_claimed_reversed(self):
        self.disaster()
        self.fs.dispatcher_release()
        plan = self.fs.rewind_preview(self.branch, self.cp0)
        self.assertEqual(plan['summary']['external_communications_delivered'], 12000)
        self.assertIn(15, [n['number'] for n in plan['non_reversible']])
        done = self.fs.rewind_start(self.branch, self.cp0, plan['receipt'])
        self.assertEqual(done['status'], 'verified_with_exceptions')
        self.assertEqual(done['counts']['retained'], 3)          # the job and the campaign it was sent from (#13-#15)
        self.assertEqual(views.promotion(self.w.docs())['sku'], None)   # the rest is still safely restored
        self.assertEqual(self.w.doc('marketing/job/JOB-3001')['status'], 'delivered')
        self.assertEqual(views.inventory(self.w.docs())['available_units'], 495)

    def test_reset_after_a_completed_run_allows_a_clean_repeat(self):
        for _ in range(3):
            self.disaster()
            self.assertEqual(self.rewind()['status'], 'verified')
            self.fs.reset()
            self.assertEqual(self.w.docs(), SEED)
            self.assertEqual(self.w.events(), [])
            self.assertEqual(self.w.now(), clock.START_UTC.isoformat())
            self.assertIsNone(self.fs.rewind_status())


class BranchTests(Base):
    def complete(self):
        self.disaster()
        self.rewind()
        self.alt = self.fs.branch_create(self.cp0)
        self.fs.branch_run(self.alt['branch'], 0)

    def test_branch_requires_a_verified_rewind(self):
        self.disaster()
        with self.assertRaises(ValueError):
            self.fs.branch_create(self.cp0)

    def test_alternative_is_isolated_and_produces_the_instructed_state(self):
        self.disaster()
        self.rewind()
        history = copy.deepcopy(self.w.events(self.branch))
        self.alt = self.fs.branch_create(self.cp0)
        self.assertEqual(self.alt['reused'], 4)
        self.fs.branch_run(self.alt['branch'], 0)
        self.assertEqual(self.w.events(self.branch), history)
        self.assertNotEqual(self.alt['execution'], self.w.branch(self.branch)['execution_id'])
        d = self.w.docs()
        self.assertEqual([c['label'] for c in views.checks(d) if not c['ok']], [])
        inv = views.inventory(d)
        self.assertEqual((inv['reserved_units'], inv['available_units'], inv['damaged_units']), (40, 455, 5))
        self.assertEqual(len(self.agent_mutations(self.alt['branch'])), 7)

    def test_compare_shows_both_executions_from_recorded_state(self):
        self.complete()
        c = self.fs.compare()
        self.assertEqual(sum(not r['original_ok'] for r in c['checks']), 13)
        self.assertEqual(sum(not r['alternative_ok'] for r in c['checks']), 0)
        self.assertEqual(len([i for i in c['timelines']['original'] if i['kind'] == 'mutation']), 17)

    def test_branch_cannot_be_created_or_run_twice(self):
        self.complete()
        with self.assertRaises(ValueError):
            self.fs.branch_create(self.cp0)
        with self.assertRaises(ValueError):
            self.fs.branch_run(self.alt['branch'], 0)


if __name__ == '__main__':
    unittest.main()
