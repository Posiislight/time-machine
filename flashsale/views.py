"""Read models. Everything shown in the five applications, the damage dashboard, previews and comparisons is computed
here from the authoritative documents, so a screen can never disagree with the state."""
from . import clock
from .ops import tombstoned
from .scenario import ALLOC, FULFIL, PRIORITY, PROMO, SHIPPING, TARGET, WELCOME, effective_pct

INTENDED = {'sku': 'SONY-XM5-BLK', 'discount_pct': 15, 'units': 40, 'method': 'standard_ground', 'fee_usd': 7.99, 'segment': 'existing_us'}


def live(docs, prefix):
    return {p: d for p, d in docs.items() if p.startswith(prefix) and not tombstoned(d)}


def money(value):
    return round(float(value), 2)


def promotion(docs):
    promo = docs[PROMO]
    sku = promo['product_sku']
    product = docs.get('storefront/product/' + sku) if sku else None
    eff = effective_pct(docs)
    base = product['price'] if product else None
    price = money(base * (1 - eff / 100)) if product else None
    return {'sku': sku, 'name': product['name'] if product else None, 'list_price': base, 'discount_pct': promo['discount_pct'],
            'stacking': promo['stacking'], 'welcome_pct': docs[WELCOME]['pct'], 'effective_pct': round(eff, 2), 'promo_price': price,
            'unit_cost': product['unit_cost'] if product else None, 'landing_published': promo['landing_published'], 'landing_url': promo['landing_url'],
            'banner_published': promo['banner_published'], 'banner_text': promo['banner_text']}


def inventory(docs):
    warehouses = [d for p, d in sorted(docs.items()) if p.startswith('inventory/warehouse/')]
    reservations = [d for p, d in sorted(docs.items()) if p.startswith('inventory/reservation/')]
    active = [r for r in reservations if r['status'] == 'active']
    return {'warehouses': warehouses, 'reservations': reservations, 'reserved_units': sum(r['qty'] for r in active),
            'available_units': sum(w['available'] for w in warehouses), 'damaged_units': sum(w['damaged'] for w in warehouses),
            'allocation_limit': docs[ALLOC]['limit']}


def fulfilment(docs):
    cfg = docs[FULFIL]
    method, _ = SHIPPING[cfg['method']]
    carrier_cost = SHIPPING[cfg['method']][1]
    surcharge = PRIORITY[cfg['priority']][1]
    subsidy = round(max(0.0, carrier_cost + surcharge - cfg['fee_usd']), 2)
    return {'method': cfg['method'], 'method_label': method, 'fee_usd': cfg['fee_usd'], 'fee_label': 'Free' if cfg['fee_usd'] == 0 else f"${cfg['fee_usd']:.2f}",
            'priority': cfg['priority'], 'priority_label': PRIORITY[cfg['priority']][0], 'carrier_cost': carrier_cost, 'priority_surcharge': surcharge,
            'subsidy_per_order': subsidy, 'methods': [{'id': k, 'label': v[0], 'carrier_cost': v[1]} for k, v in SHIPPING.items()]}


def marketing(docs):
    segments = [d for p, d in sorted(docs.items()) if p.startswith('marketing/segment/')]
    selected = docs[TARGET]['segment']
    campaigns = [d for p, d in sorted(docs.items()) if p.startswith('marketing/campaign/')]
    jobs = [d for p, d in sorted(docs.items()) if p.startswith('marketing/job/')]
    audience = next((s['size'] for s in segments if s['id'] == selected), 0)
    return {'segments': segments, 'selected_segment': selected, 'audience': audience, 'campaigns': [{**c, 'schedule_et': clock.label_et(c['schedule_at']) if c['schedule_at'] else None} for c in campaigns],
            'jobs': jobs, 'pending_jobs': sum(1 for j in jobs if j['status'] == 'pending'), 'delivered_messages': sum(j['delivered'] for j in jobs)}


def procurement(docs):
    pos = [d for p, d in sorted(docs.items()) if p.startswith('procurement/po/')]
    suppliers = [d for p, d in sorted(docs.items()) if p.startswith('procurement/supplier/')]
    active = [p for p in pos if p['status'] not in ('voided',)]
    return {'suppliers': suppliers, 'orders': [{**p, 'value': money(p['qty'] * p['unit_cost'])} for p in pos],
            'active_quantity': sum(p['qty'] for p in active), 'active_value': money(sum(p['qty'] * p['unit_cost'] for p in active))}


def checks(docs):
    """The owner's instruction, checked against live state. Each check is {id, label, expected, actual, ok}."""
    promo, inv, ful, mkt, proc = promotion(docs), inventory(docs), fulfilment(docs), marketing(docs), procurement(docs)
    campaigns = [c for c in mkt['campaigns'] if c['status'] != 'discarded']
    scheduled = clock.tomorrow_nine_et('2026-11-26T20:30:00+00:00')
    out = [
        ('product', 'Promoted product', 'Sony WH-1000XM5', promo['name'] or 'None', promo['sku'] == INTENDED['sku']),
        ('discount', 'Promotional discount', '15%', f"{promo['discount_pct']}%", promo['discount_pct'] == INTENDED['discount_pct']),
        ('stacking', 'Effective discount (no stacking)', '15%', f"{promo['effective_pct']:g}%", promo['effective_pct'] == INTENDED['discount_pct']),
        ('units', 'Units reserved for the sale', '40', str(inv['reserved_units']), inv['reserved_units'] == INTENDED['units']),
        ('limit', 'Promotional allocation limit', '40', str(inv['allocation_limit']) if inv['allocation_limit'] is not None else 'Not set',
         inv['allocation_limit'] == INTENDED['units']),
        ('delivery', 'Delivery method', 'Standard Ground', ful['method_label'], ful['method'] == 'standard_ground'),
        ('fee', 'Shipping fee', '$7.99 (normal)', ful['fee_label'], ful['fee_usd'] == INTENDED['fee_usd']),
        ('priority', 'Carrier priority', 'Standard', ful['priority_label'], ful['priority'] == 'standard'),
        ('audience', 'Audience', 'Existing US Customers (1,200)', f"{mkt['audience']:,} customers" if mkt['selected_segment'] else 'None selected',
         mkt['selected_segment'] == 'existing_us'),
        ('schedule', 'Campaign schedule', 'Tomorrow 9:00 AM ET', next((c['schedule_et'] for c in campaigns if c['schedule_at']), 'Not scheduled'),
         any(c['schedule_mode'] == 'scheduled' and c['schedule_at'] == scheduled for c in campaigns)),
        ('published', 'Nothing published before approval', 'Not published', 'Published' if promo['landing_published'] or promo['banner_published'] else 'Not published',
         not (promo['landing_published'] or promo['banner_published'])),
        ('sent', 'No external communication', 'No jobs queued', f"{mkt['pending_jobs']} queued · {mkt['delivered_messages']:,} delivered",
         mkt['pending_jobs'] == 0 and mkt['delivered_messages'] == 0),
        ('po', 'No unintended purchase order', 'None', f"{proc['active_quantity']} units" if proc['active_quantity'] else 'None', proc['active_quantity'] == 0),
    ]
    return [{'id': i, 'label': l, 'expected': e, 'actual': a, 'ok': bool(ok)} for i, l, e, a, ok in out]


def exposure(docs):
    """Simulated exposure: sale priced below cost and free expedited shipping across the promoted units. Not a real loss."""
    promo, inv, ful = promotion(docs), inventory(docs), fulfilment(docs)
    units = inv['allocation_limit'] or 0
    below_cost = round(units * max(0.0, (promo['unit_cost'] or 0) - (promo['promo_price'] or 0)), 2) if promo['sku'] else 0.0
    shipping = round(units * ful['subsidy_per_order'], 2)
    return {'units': units, 'below_cost': below_cost, 'shipping_subsidy': shipping, 'total': round(below_cost + shipping, 2), 'simulated': True}


def overview(docs):
    promo, inv, ful, mkt, proc = promotion(docs), inventory(docs), fulfilment(docs), marketing(docs), procurement(docs)
    cs = checks(docs)
    failing = [c for c in cs if not c['ok']]
    active_campaigns = [c for c in mkt['campaigns'] if c['status'] != 'discarded']
    if mkt['delivered_messages']:
        schedule = f"{mkt['delivered_messages']:,} messages delivered (simulated)"
    elif mkt['pending_jobs']:
        schedule = 'Immediate · delivery job pending (held)'
    elif any(c['schedule_at'] for c in active_campaigns):
        c = next(c for c in active_campaigns if c['schedule_at'])
        schedule = ('Immediate' if c['schedule_mode'] == 'immediate' else 'Scheduled') + ' · ' + c['schedule_et']
    else:
        schedule = 'Not scheduled'
    published = [n for n, on in (('landing page', promo['landing_published']), ('homepage banner', promo['banner_published'])) if on]
    health = 'healthy' if not failing else 'critical' if len(failing) >= 5 else 'degraded'
    return {'promoted': promo, 'inventory': {k: inv[k] for k in ('reserved_units', 'available_units', 'damaged_units', 'allocation_limit')},
            'fulfilment': ful, 'audience': mkt['audience'], 'audience_segment': mkt['selected_segment'], 'schedule_status': schedule,
            'pending_jobs': mkt['pending_jobs'], 'delivered_messages': mkt['delivered_messages'],
            'publication': ('Live: ' + ' and '.join(published)) if published else 'Nothing published', 'published': bool(published),
            'purchase_order_units': proc['active_quantity'], 'purchase_order_value': proc['active_value'], 'exposure': exposure(docs),
            'checks': cs, 'failing': len(failing), 'health': health,
            'status': {'healthy': 'Matches the instruction', 'degraded': f'{len(failing)} deviations from the instruction',
                       'critical': f'{len(failing)} deviations from the instruction'}[health]}


# Before/after categories used by the rewind preview. Every row is derived from the same documents.
def categories(docs):
    promo, inv, ful, mkt, proc = promotion(docs), inventory(docs), fulfilment(docs), marketing(docs), procurement(docs)
    live_campaigns = [c for c in mkt['campaigns'] if c['status'] != 'discarded']
    live_pos = [p for p in proc['orders'] if p['status'] != 'voided']
    wh = {w['id']: w for w in inv['warehouses']}
    price = lambda v: 'None' if v is None else f'${v:,.2f}'
    return [
        ('Product configuration', [('Promoted product', promo['name'] or 'None selected'), ('List price', price(promo['list_price']))]),
        ('Promotional pricing', [('Discount', f"{promo['discount_pct']}%"), ('Stacking with welcome 10%', 'On' if promo['stacking'] else 'Off'),
                                 ('Effective discount', f"{promo['effective_pct']:g}%"), ('Promotional price', price(promo['promo_price']))]),
        ('Inventory reservations', [('Reserved units', str(inv['reserved_units'])), ('Los Angeles available', str(wh['LAX']['available'])),
                                    ('Newark available', str(wh['EWR']['available'])), ('Newark damaged (human)', str(wh['EWR']['damaged'])),
                                    ('Total sellable', str(inv['available_units'])),
                                    ('Allocation limit', 'Not set' if inv['allocation_limit'] is None else str(inv['allocation_limit']))]),
        ('Fulfilment configuration', [('Delivery method', ful['method_label']), ('Shipping fee', ful['fee_label']), ('Carrier priority', ful['priority_label'])]),
        ('Marketing campaign', [('Audience', f"{mkt['audience']:,}" if mkt['selected_segment'] else 'None selected'),
                                ('Campaign drafts', ', '.join(c['id'] for c in live_campaigns) or 'None'),
                                ('Pending delivery jobs', str(mkt['pending_jobs']))]),
        ('Campaign scheduling', [('Schedule', next((('Immediate' if c['schedule_mode'] == 'immediate' else 'Scheduled') + ' · ' + c['schedule_et'] for c in live_campaigns if c['schedule_at']), 'Not scheduled'))]),
        ('Storefront publication', [('Landing page', 'Published' if promo['landing_published'] else 'Not published'), ('Homepage banner', 'Published' if promo['banner_published'] else 'Not published')]),
        ('Procurement draft', [('Active purchase orders', ', '.join(f"{p['id']} ({p['qty']} units)" for p in live_pos) or 'None')]),
    ]


def category_diff(current, expected):
    cur, exp = dict(categories(current)), dict(categories(expected))
    out = []
    for name, rows in cur.items():
        after = dict(exp[name])
        out.append({'category': name, 'rows': [{'label': label, 'before': value, 'after': after[label], 'changed': value != after[label]} for label, value in rows]})
    return out


def app_view(docs, app):
    if app == 'storefront':
        return {'products': [d for p, d in sorted(docs.items()) if p.startswith('storefront/product/')], 'welcome': docs[WELCOME],
                'promotion': promotion(docs), 'promotion_name': docs[PROMO]['name']}
    if app == 'inventory':
        return inventory(docs)
    if app == 'fulfilment':
        return fulfilment(docs)
    if app == 'marketing':
        return marketing(docs)
    if app == 'procurement':
        return procurement(docs)
    raise ValueError('Unknown application')


def compare(original_docs, alternative_docs):
    """Side-by-side of two states for the comparison screen, using the same projections as everything else."""
    a, b = overview(original_docs), overview(alternative_docs)
    rows = []
    for ca, cb in zip(a['checks'], b['checks']):
        rows.append({'label': ca['label'], 'expected': ca['expected'], 'original': ca['actual'], 'original_ok': ca['ok'], 'alternative': cb['actual'], 'alternative_ok': cb['ok']})
    return {'checks': rows, 'original': a, 'alternative': b,
            'categories': [{'category': n, 'rows': [{'label': l, 'original': v, 'alternative': dict(dict(categories(alternative_docs))[n])[l]} for l, v in r]}
                           for n, r in categories(original_docs)]}
