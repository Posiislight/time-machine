"""UI test fixture: one live-style session shaped like a real auto-run (many no-change steps, a few cart changes, the
address-change email). Written straight into a data folder for screenshots of grouping and approvals only.

It is NOT a real run: the session title says "[UI test fixture]" and no Maritime computer or store is involved.
Usage: python ui-evidence/seed_ui_fixture.py <TIME_MACHINE_DATA folder>   (run from the repository root)
"""
import sys

sys.path.insert(0, '.')
from core import Store          # noqa: E402
from sessions import Sessions   # noqa: E402

CART = {'store:cart:item:pens:qty': 5, 'store:cart:item:paper:qty': 10, 'store:cart:shipping': 'Standard', 'store:cart:address': 'HQ',
        'store:cart:total': 539.25}
REASONS = [
    "I can see the Northwind cart page is open. I'll click on the pens quantity field to edit it.",
    "The quantity field is focused. I'll type 12 into it.",
    "Now I'll press Tab to move to the next field so the value is accepted.",
    "I'll scroll down to see the paper line and the Update quantity button.",
    "Let me click 'Update quantity' to commit the pens change. No payment or order will be placed.",
    "I'll click on the paper quantity field.",
    "I'll type 6 into the paper quantity field.",
    "I'll scroll down to the shipping options.",
    "Let me click 'Update quantity' for the paper line.",
    "I'll click the Next-day shipping option.",
    "I'll click on the delivery address dropdown to choose Warehouse B.",
    "The dropdown now shows 'Warehouse B', but the summary still reads Head office. I'll click 'Set address' to apply it.",
]
CHANGES = {4: {'store:cart:item:pens:qty': 12}, 8: {'store:cart:item:paper:qty': 6}, 9: {'store:cart:shipping': 'Next-day'},
           11: {'store:cart:address': 'Warehouse B'}}

sessions = Sessions(Store(sys.argv[1]))
sid = sessions.create('[UI test fixture] Restock office supplies (live-shaped)',
                      {'agent': {'recovery': 'logical', 'state': {'computer': 'fixture-computer'}}})
sessions.record(sid, 'session_autorun_started', {'task': 'fixture'})
sessions.checkpoint(sid, 'Before the task')
cart = dict(CART)
for i, text in enumerate(REASONS):
    change = CHANGES.get(i, {})
    after = {**cart, **change}
    eid = sessions.effect(sid, f'fx-{i}', 'external', 'completed', text, probe={'source': 'store', 'target': {}}, before=dict(cart),
                          inverse='restore' if change else None, meta={'channel': 'autorun', 'resources': ['https://northwind-supply.test/cart']})
    sessions.observe(sid, eid, after, {k: 'state' for k in change}, 'restore' if change else None)
    cart = after
mail = sessions.effect(sid, 'fx-11:appended', 'message', 'completed',
                       "Set address: side effect seen (1 new entry): Email to procurement@acme.example: Delivery address changed to Warehouse B",
                       meta={'channel': 'autorun', 'category': 'send'})
print(sid)
