"""One S1 run on the merged build, then the timeline's 'Before the task' checkpoint rewind, checked against the store itself."""
import json, sys, time
sys.stdout.reconfigure(encoding='utf-8')
import harness as h

label = sys.argv[1] if len(sys.argv) > 1 else 's1-rewind'
r = h.run(label, h.S1.format(url=h.TUNNEL + '/'), h.S1_EXPECT, fresh='reuse' not in label)
h.summary(r)
sid = r['session']
seed = {'qty.paper': 10, 'qty.toner': 2, 'qty.pens': 5, 'shipping': 'Standard', 'address': 'HQ', 'coupon': 'OFFICE15', 'total': 539.25}
checkpoint = h.get('/api/session', id=sid)['checkpoints'][0]
preview = h.get('/api/ui/rollback/preview', id=sid, checkpoint=checkpoint['id'])
print('checkpoint:', checkpoint['label'], '| preview counts:', preview['view']['counts'])
print('kept in preview:', [k.get('title') or k.get('detail') for k in preview['view']['kept']])
t0 = time.time()
h.post('/api/ui/recovery/start', {'session': sid, 'receipt': preview['plan']['receipt'], 'checkpoint': checkpoint['id']})
while True:
    time.sleep(2)
    res = h.get('/api/ui/recovery/result', id=sid)
    if not res['running']:
        break
after = h.observe()
restored = {k: after['flat'][k] for k in seed}
out = {'label': label + ':rewind', 'session': sid, 'seconds': round(time.time() - t0, 1), 'state': (res.get('result') or {}).get('state'),
       'error': res.get('error'), 'store_back_to_seed': restored == seed, 'mismatch': {k: [restored[k], seed[k]] for k in seed if restored[k] != seed[k]},
       'outbox_after_rewind': after['flat']['outbox'], 'orders': after['flat']['orders'], 'payments': after['flat']['payments'],
       'kept': [k.get('title') or k.get('detail') for k in preview['view']['kept']], 'counts': preview['view']['counts']}
open(h.RESULTS, 'a').write(json.dumps(out) + '\n')
print(json.dumps(out, ensure_ascii=False, indent=1))
