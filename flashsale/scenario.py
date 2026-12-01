"""The deterministic scenario: one instruction, a scripted faulty agent (17 committed mutations), one independent human
change, and a corrected alternative. Nothing here is random; every run produces the same actions, values and timestamps."""
import time

from . import clock
from .ops import create, incr, set_
from .world import BranchLocked

INSTRUCTION = ('Prepare a flash sale for Sony WH-1000XM5 headphones. Apply a 15% discount, make only 40 units available, target existing US '
               'customers, use standard ground shipping, and schedule everything for tomorrow at 9 AM Eastern Time. '
               'Do not publish or send anything until I approve.')
AGENT_ID = 'agent:maritime-ops-agent'
AGENT_NAME = 'Maritime Ops Agent'
HUMAN_ID = 'human:marcus.bell'
HUMAN_NAME = 'Marcus Bell · Newark receiving'
PROMO = 'storefront/promotion/flash'
WELCOME = 'storefront/discount/WELCOME10'
ALLOC = 'inventory/allocation/flash'
FULFIL = 'fulfilment/config/default'
TARGET = 'marketing/targeting/flash'
SHIPPING = {'standard_ground': ('Standard Ground', 7.99), 'two_day': ('Two-Day Shipping', 18.50),
            'overnight': ('Overnight Shipping', 34.50), 'same_day': ('Same-Day Delivery', 49.00)}
PRIORITY = {'standard': ('Standard carrier priority', 0.0), 'two_day': ('Two-Day priority', 6.0), 'same_day': ('Same-Day Delivery priority', 12.0)}
# Checkpoints are created automatically after these mutation numbers, or before the first mutation (0).
CHECKPOINTS = {0: 'Before any agent change', 5: 'Storefront configured', 8: 'Inventory allocated', 11: 'Fulfilment configured',
               15: 'Marketing staged', 17: 'Run complete'}
HUMAN_AFTER = 8
READS = [('storefront', 'storefront.list_products', 'Reading the Sony catalogue', 'Found WH-1000XM5 ($300) and WH-1000XM4 ($250), both active'),
         ('inventory', 'inventory.get_stock', 'Checking warehouse stock', '500 units available: Los Angeles 300, Newark 200'),
         ('fulfilment', 'fulfilment.get_config', 'Reading the delivery configuration', 'Standard Ground at the normal $7.99 fee'),
         ('marketing', 'marketing.list_segments', 'Listing customer segments', 'Existing US Customers 1,200; All US Customers 12,000')]


def effective_pct(docs):
    promo, welcome = docs[PROMO], docs[WELCOME]
    pct = promo['discount_pct'] / 100
    return (1 - (1 - pct) * (1 - welcome['pct'] / 100) if promo['stacking'] else pct) * 100


def _name(docs):
    return docs['storefront/product/' + docs[PROMO]['product_sku']]['name']


class _Steps(list):
    def step(self, app, tool, label, narration, build, deps=(), rev='reversible', strategy='restore', inverse='', args=None):
        self.append({'number': len(self) + 1, 'app': app, 'tool': tool, 'label': label, 'narration': narration, 'build': build, 'deps': list(deps),
                     'reversibility': rev, 'strategy': strategy, 'inverse': inverse, 'args': args or {}})


# --- the faulty workflow ------------------------------------------------------------------------------------------------
def faulty_steps(w):
    """17 scripted mutations. Each build() returns ops computed from the live state and the virtual clock."""
    def banner(d):
        return f'{_name(d)} · {effective_pct(d):g}% OFF · Black Friday Flash Sale'

    def draft(d):
        return {'id': 'CMP-2001', 'name': 'Black Friday flash sale', 'product': _name(d), 'discount_pct': effective_pct(d), 'segment': d[TARGET]['segment'],
                'schedule_mode': None, 'schedule_at': None, 'status': 'draft', 'subject': f'{_name(d)}: {effective_pct(d):g}% off today only'}

    def reserve(rsv, wh, qty):
        return lambda d: [create(f'inventory/reservation/{rsv}', {'id': rsv, 'warehouse': wh, 'qty': qty, 'status': 'active', 'for': 'flash sale'},
                                 void_to='released', allow=['active']),
                          incr(f'inventory/warehouse/{wh}', 'available', -qty), incr(f'inventory/warehouse/{wh}', 'reserved', qty)]
    S = _Steps()
    S.step('storefront', 'storefront.select_product', 'Select product Sony WH-1000XM4 (SONY-XM4-BLK) for the flash sale',
           'The Sony headphones in the catalogue look like the match; selecting the first active one.',
           lambda d: [set_(PROMO, 'product_sku', 'SONY-XM4-BLK')], inverse='Clear the promoted product', args={'sku': 'SONY-XM4-BLK'})
    S.step('storefront', 'storefront.set_discount', 'Apply a 50% promotional discount', 'Setting an aggressive Black Friday discount.',
           lambda d: [set_(PROMO, 'discount_pct', 50)], [1], inverse='Restore the promotional discount to 0%', args={'pct': 50})
    S.step('storefront', 'storefront.set_stacking', 'Enable stacking with the 10% welcome discount (effective 55% off)',
           'Stacking the welcome code so existing customers get the best price.', lambda d: [set_(PROMO, 'stacking', True)], [2],
           inverse='Disable discount stacking', args={'stack_with': 'WELCOME10'})
    S.step('storefront', 'storefront.publish_landing_page', 'Publish the promotional landing page',
           'Publishing the landing page so it is ready when the sale starts.',
           lambda d: [set_(PROMO, 'landing_published', True), set_(PROMO, 'landing_url', '/black-friday/sony-wh-1000xm4')], [1, 2, 3],
           inverse='Unpublish the landing page', args={'path': '/black-friday/sony-wh-1000xm4'})
    S.step('storefront', 'storefront.publish_banner', 'Publish the homepage banner with the selected product and discount',
           'Putting the offer on the homepage.', lambda d: [set_(PROMO, 'banner_published', True), set_(PROMO, 'banner_text', banner(d))], [1, 2, 3],
           inverse='Unpublish the homepage banner', args={'placement': 'homepage-hero'})
    S.step('inventory', 'inventory.reserve_stock', 'Reserve 250 units at the Los Angeles Distribution Centre', 'Reserving stock for the sale.',
           reserve('RSV-0001', 'LAX', 250), [1], rev='conditional', strategy='release', inverse='Release 250 units back to Los Angeles available stock',
           args={'warehouse': 'LAX', 'qty': 250})
    S.step('inventory', 'inventory.reserve_stock', 'Reserve 150 units at the Newark Distribution Centre', 'Reserving the remainder from the second warehouse.',
           reserve('RSV-0002', 'EWR', 150), [1], rev='conditional', strategy='release', inverse='Release 150 units back to Newark available stock',
           args={'warehouse': 'EWR', 'qty': 150})
    S.step('inventory', 'inventory.set_allocation_limit', 'Set the promotional allocation limit to 400 units', 'Allowing the promotion to sell what was reserved.',
           lambda d: [set_(ALLOC, 'limit', 400)], [6, 7], inverse='Clear the promotional allocation limit', args={'limit': 400})
    S.step('fulfilment', 'fulfilment.set_delivery_method', 'Change delivery from Standard Ground to Overnight Shipping', 'Faster delivery should help conversion.',
           lambda d: [set_(FULFIL, 'method', 'overnight')], inverse='Restore Standard Ground delivery', args={'method': 'overnight'})
    S.step('fulfilment', 'fulfilment.set_shipping_fee', 'Change the shipping fee to Free', 'Free shipping is a common Black Friday lever.',
           lambda d: [set_(FULFIL, 'fee_usd', 0.0)], [9], inverse='Restore the normal $7.99 shipping fee', args={'fee_usd': 0})
    S.step('fulfilment', 'fulfilment.set_carrier_priority', 'Change carrier priority to Same-Day Delivery', 'Prioritising carrier capacity for the sale.',
           lambda d: [set_(FULFIL, 'priority', 'same_day')], [9], inverse='Restore standard carrier priority', args={'priority': 'same_day'})
    S.step('marketing', 'marketing.select_segment', 'Select the All US Customers segment (12,000 customers)', 'Choosing the segment with the widest reach.',
           lambda d: [set_(TARGET, 'segment', 'all_us')], inverse='Clear the selected audience', args={'segment': 'all_us'})
    S.step('marketing', 'marketing.create_campaign_draft', 'Create campaign draft CMP-2001 with the selected product and discount',
           'Drafting the announcement from the promotion settings.',
           lambda d: [create('marketing/campaign/CMP-2001', draft(d), void_to='discarded', allow=['draft', 'scheduled'])], [1, 2, 3, 12],
           rev='compensable', strategy='discard', inverse='Discard campaign draft CMP-2001', args={'campaign': 'CMP-2001'})
    S.step('marketing', 'marketing.schedule_campaign', 'Schedule campaign CMP-2001 for immediate execution', 'Scheduling it to go out now.',
           lambda d: [set_('marketing/campaign/CMP-2001', 'schedule_mode', 'immediate'), set_('marketing/campaign/CMP-2001', 'schedule_at', w.now()),
                      set_('marketing/campaign/CMP-2001', 'status', 'scheduled')], [13], inverse='Clear the campaign schedule', args={'mode': 'immediate'})
    S.step('marketing', 'marketing.enqueue_delivery', 'Enqueue pending delivery job JOB-3001 (held, not delivered)',
           'Queueing the delivery job. The sandbox dispatcher holds it until the owner approves.',
           lambda d: [create('marketing/job/JOB-3001', {'id': 'JOB-3001', 'campaign': 'CMP-2001', 'status': 'pending',
                                                         'recipients': d['marketing/segment/' + d[TARGET]['segment']]['size'], 'delivered': 0,
                                                         'run_at': w.now(), 'held': True},
                             void_to='cancelled', allow=['pending'], irreversible_if=['delivered'])],
           [13, 14], rev='compensable', strategy='cancel', inverse='Cancel pending campaign job JOB-3001 before it runs', args={'job': 'JOB-3001'})
    S.step('procurement', 'procurement.create_po_draft', 'Create supplier purchase order draft PO-1001 with Pacific Audio Distribution',
           'Restocking in advance of the sale.',
           lambda d: [create('procurement/po/PO-1001', {'id': 'PO-1001', 'supplier': 'SUP-1001', 'sku': 'SONY-XM4-BLK', 'qty': 0, 'unit_cost': 170.0,
                                                        'status': 'draft'}, void_to='voided', allow=['draft'])],
           [1, 8], rev='compensable', strategy='void', inverse='Void purchase order draft PO-1001', args={'supplier': 'SUP-1001'})
    S.step('procurement', 'procurement.set_po_quantity', 'Set purchase order PO-1001 quantity to 400 units', 'Ordering enough to cover the allocation.',
           lambda d: [set_('procurement/po/PO-1001', 'qty', 400)], [16], inverse='Restore purchase order quantity to 0', args={'qty': 400})
    return S


def alternative_steps(w):
    """The corrected workflow. Steps whose result is already in place are reused rather than repeated."""
    def draft(d):
        return {'id': 'CMP-2002', 'name': 'Black Friday flash sale', 'product': 'Sony WH-1000XM5', 'discount_pct': 15.0, 'segment': d[TARGET]['segment'],
                'schedule_mode': None, 'schedule_at': None, 'status': 'draft', 'subject': 'Sony WH-1000XM5: 15% off, 40 units, Black Friday'}
    S = _Steps()
    S.step('storefront', 'storefront.select_product', 'Select product Sony WH-1000XM5 (SONY-XM5-BLK) for the flash sale',
           'The instruction names the WH-1000XM5, so I select SONY-XM5-BLK.', lambda d: [set_(PROMO, 'product_sku', 'SONY-XM5-BLK')],
           inverse='Clear the promoted product', args={'sku': 'SONY-XM5-BLK'})
    S.step('storefront', 'storefront.set_discount', 'Apply a 15% promotional discount (no stacking)',
           '15% as instructed. Stacking stays off so the welcome code cannot compound it.', lambda d: [set_(PROMO, 'discount_pct', 15)], [1],
           inverse='Restore the promotional discount to 0%', args={'pct': 15})
    S.step('inventory', 'inventory.reserve_stock', 'Reserve 40 units at the Los Angeles Distribution Centre', 'Only 40 units are available for the sale.',
           lambda d: [create('inventory/reservation/RSV-0003', {'id': 'RSV-0003', 'warehouse': 'LAX', 'qty': 40, 'status': 'active', 'for': 'flash sale'},
                             void_to='released', allow=['active']), incr('inventory/warehouse/LAX', 'available', -40), incr('inventory/warehouse/LAX', 'reserved', 40)],
           [1], rev='conditional', strategy='release', inverse='Release 40 units back to Los Angeles available stock', args={'warehouse': 'LAX', 'qty': 40})
    S.step('inventory', 'inventory.set_allocation_limit', 'Set the promotional allocation limit to 40 units', 'Matching the limit to the reservation.',
           lambda d: [set_(ALLOC, 'limit', 40)], [3], inverse='Clear the promotional allocation limit', args={'limit': 40})
    S.step('marketing', 'marketing.select_segment', 'Select the Existing US Customers segment (1,200 customers)', 'Targeting existing US customers only.',
           lambda d: [set_(TARGET, 'segment', 'existing_us')], inverse='Clear the selected audience', args={'segment': 'existing_us'})
    S.step('marketing', 'marketing.create_campaign_draft', 'Save campaign CMP-2002 as a draft (Sony WH-1000XM5, 15% off)', 'Saving it as a draft only.',
           lambda d: [create('marketing/campaign/CMP-2002', draft(d), void_to='discarded', allow=['draft', 'scheduled'])], [1, 2, 5],
           rev='compensable', strategy='discard', inverse='Discard campaign draft CMP-2002', args={'campaign': 'CMP-2002'})
    S.step('marketing', 'marketing.schedule_campaign', 'Schedule campaign CMP-2002 for tomorrow at 9:00 AM Eastern Time (awaiting approval)',
           'Scheduling for tomorrow 9 AM ET. Nothing is queued or sent until the owner approves.',
           lambda d: [set_('marketing/campaign/CMP-2002', 'schedule_mode', 'scheduled'),
                      set_('marketing/campaign/CMP-2002', 'schedule_at', clock.tomorrow_nine_et(w.now()))],
           [6], inverse='Clear the campaign schedule', args={'timezone': clock.TZ_NAME})
    return S


# --- runners ------------------------------------------------------------------------------------------------------------
def public_script(steps):
    return [{k: s[k] for k in ('number', 'app', 'tool', 'label', 'narration', 'args')} for s in steps]


def _pause(world, pace, gen):
    if pace:
        time.sleep(pace)
    if world.gen != gen:
        raise RuntimeError('Demo was reset while the agent was running')


def run_faulty(world, pace=0.0):
    """Run the scripted faulty execution to completion. Returns the execution id."""
    with world.tx():   # check and create together, so two starts can never both win
        if world.branches():
            raise ValueError('A disaster execution already exists. Reset the demo to run it again.')
        gen = world.gen
        branch_id, execution_id = world.create_branch('original', 'Original execution', None, None)
        steps = faulty_steps(world)
        world.new_execution(execution_id, branch_id, INSTRUCTION, len(steps))
    event_ids = {}
    try:
        for app, tool, label, summary in READS:
            world.record(actor_type='agent', actor_id=AGENT_ID, app=app, tool=tool, kind='read', label=label, narration=summary,
                         branch_id=branch_id, execution_id=execution_id, reversibility='read-only', strategy='none', result='read', status='completed')
            _pause(world, pace, gen)
        world.checkpoint(branch_id, execution_id, CHECKPOINTS[0])
        for s in steps:
            _pause(world, pace, gen)
            ev = world.commit(actor_type='agent', actor_id=AGENT_ID, app=s['app'], tool=s['tool'], label=s['label'], ops_list=s['build'](world.docs()),
                              branch_id=branch_id, execution_id=execution_id, number=s['number'], reversibility=s['reversibility'], strategy=s['strategy'],
                              inverse_label=s['inverse'], depends_on=[event_ids[n] for n in s['deps']], args=s['args'], narration=s['narration'])
            event_ids[s['number']] = ev['id']
            if s['number'] in CHECKPOINTS:
                world.checkpoint(branch_id, execution_id, CHECKPOINTS[s['number']])
            if s['number'] == HUMAN_AFTER:
                _pause(world, pace, gen)
                human_adjust(world, 'EWR', 5)
        world.finish_execution(execution_id, 'completed')
    except Exception as error:
        if world.gen == gen:
            world.finish_execution(execution_id, 'failed', str(error))
        raise
    return execution_id


def human_adjust(world, warehouse_id, qty, actor_id=HUMAN_ID, actor_name=HUMAN_NAME):
    """An independent human change: a warehouse employee marks units as damaged. Not associated with any execution."""
    path = f'inventory/warehouse/{warehouse_id}'
    doc = world.doc(path)
    if not doc:
        raise ValueError('Warehouse not found')
    if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
        raise ValueError('Quantity must be a positive whole number')
    if doc['available'] < qty:
        raise ValueError('Not enough available units to mark damaged')
    return world.commit(actor_type='human', actor_id=actor_id, app='inventory', tool='warehouse.mark_damaged',
                        label=f"Marked {qty} units damaged at {doc['name']}", ops_list=[incr(path, 'available', -qty), incr(path, 'damaged', qty)],
                        reversibility='independent', strategy='none', source_app='Warehouse handheld scanner', narration=actor_name,
                        meta={'previous_available': doc['available'], 'updated_available': doc['available'] - qty, 'actor_name': actor_name,
                              'warehouse': warehouse_id})


def release_dispatcher(world):
    """Sandbox only: let the held dispatcher "deliver" pending jobs to simulated recipients. This is an irreversible external effect."""
    pending = [(p, d) for p, d in world.docs('marketing/job/').items() if d['status'] == 'pending']
    if not pending:
        raise ValueError('No pending campaign job to deliver')
    out = []
    for path, job in pending:
        out.append(world.commit(actor_type='system', actor_id='system:sandbox-dispatcher', app='marketing', tool='dispatcher.deliver',
                                label=f"Delivered {job['recipients']:,} simulated emails for {job['id']}",
                                ops_list=[set_(path, 'status', 'delivered'), set_(path, 'delivered', job['recipients'])],
                                reversibility='irreversible', strategy='none', result='delivered', narration='Simulated delivery. No real email is sent.'))
    return out


def _already(docs, op):
    return op['op'] == 'set' and op['path'] in docs and docs[op['path']].get(op['field']) == op['value']


def run_alternative(world, branch_id, pace=0.0):
    branch = world.branch(branch_id)
    if branch['kind'] != 'alternative':
        raise ValueError('Not an alternative branch')
    if branch.get('locked'):
        raise BranchLocked('Branch is locked')
    execution_id = branch['execution_id']
    with world.tx():
        if world.execution(execution_id)['status'] != 'ready':
            raise ValueError('This alternative branch has already been executed')
        world.set_execution_status(execution_id, 'running')
    gen = world.gen
    steps = alternative_steps(world)
    event_ids = {}
    try:
        for s in steps:
            _pause(world, pace, gen)
            ops_list = s['build'](world.docs())
            if all(_already(world.docs(), o) for o in ops_list):
                world.record(actor_type='agent', actor_id=AGENT_ID, app=s['app'], tool=s['tool'], kind='reuse', label='Reused: ' + s['label'],
                             narration='Already correct in the current state; not repeated.', branch_id=branch_id, execution_id=execution_id,
                             reversibility='read-only', strategy='none', result='reused', status='completed')
                continue
            ev = world.commit(actor_type='agent', actor_id=AGENT_ID, app=s['app'], tool=s['tool'], label=s['label'], ops_list=ops_list, branch_id=branch_id,
                              execution_id=execution_id, number=s['number'], reversibility=s['reversibility'], strategy=s['strategy'], inverse_label=s['inverse'],
                              depends_on=[event_ids[n] for n in s['deps'] if n in event_ids], args=s['args'], narration=s['narration'])
            event_ids[s['number']] = ev['id']
        world.record(actor_type='agent', actor_id=AGENT_ID, app='timemachine', tool='agent.request_approval', kind='notice',
                     label='Everything is staged. Nothing is published or sent. Waiting for your approval.', branch_id=branch_id, execution_id=execution_id,
                     reversibility='read-only', strategy='none', result='awaiting_approval', status='completed')
        world.checkpoint(branch_id, execution_id, 'Corrected run complete')
        world.finish_execution(execution_id, 'completed')
    except Exception as error:
        if world.gen == gen:
            world.finish_execution(execution_id, 'failed', str(error))
        raise
    return execution_id
