"""What can be undone, scenario by scenario, checked against each app's own data.

    python tests/test_scenarios.py      prints the coverage table

Time Machine's report is never the evidence: every scenario compares `truth()` with what it should be, and separately
checks that the report said the right thing."""
import copy
import shutil
import sys
import unittest
from pathlib import Path

if __name__ == '__main__':
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]

from outcomes import CONFIRMED, CONFLICT, FAILED, IRREVERSIBLE, PARTIAL, UNCERTAIN, UNSUPPORTED
from scenario_world import World

SCENARIOS = []


def scenario(group, title):
    def add(fn):
        SCENARIOS.append((group, title, fn))
        return fn
    return add


class Check(Exception):
    pass


def same(actual, expected, what='the app'):
    if actual != expected:
        raise Check(f'{what}: expected {expected!r}, got {actual!r}')


# -- edits ---------------------------------------------------------------------------------------------------------------
@scenario('Edits', 'One field')
def one_field(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Edits', 'Several fields at once')
def several_fields(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG', body='x', status='closed')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Edits', 'The same field twice, both undone')
def same_field_twice(w):
    was = w.tracker.truth()
    w.do('tracker', 'update_ticket', id='TCK-1', title='one')
    w.do('tracker', 'update_ticket', id='TCK-1', title='two')
    r = w.undo()
    same(set(r.states.values()), {CONFIRMED}, 'report'); same(w.tracker.truth(), was)


@scenario('Edits', 'Two fields of one item, only the first undone')
def independent_fields(w):
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    w.do('tracker', 'update_ticket', id='TCK-1', status='closed')
    r = w.undo(e)
    same(len(r.plan['steps']), 1, 'steps'); same(r[e], CONFIRMED, 'report')
    same((w.tracker.tickets['TCK-1']['title'], w.tracker.tickets['TCK-1']['status']), ('Printer jam', 'closed'))


@scenario('Edits', 'A field that was empty')
def empty_field(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', assignee='bob')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same((w.tracker.truth()['TCK-1']['assignee'] or None), was['TCK-1']['assignee'])


@scenario('Edits', 'Nested fields, wrapped replies, kebab-case names')
def nested(w):
    was = w.wiki.truth()
    e, _ = w.do('wiki', 'wiki-patch-page', page_id='pg-100', properties={'Stage': {'select': {'name': 'Final'}}, 'Budget': {'number': 9}})
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.wiki.truth(), was)


@scenario('Edits', 'A price, in camelCase')
def price(w):
    was = w.catalog.truth()
    e, _ = w.do('catalog', 'updateProduct', productId='prd-1', price=34.9)
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.catalog.truth(), was)


@scenario('Edits', 'A list written as names but read as objects')
def list_shape(w):
    was = w.catalog.truth()
    e, _ = w.do('catalog', 'updateProduct', productId='prd-1', tags=['sale', 'coffee'])
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.catalog.truth(), was)


@scenario('Edits', 'A person written as a name but read as an object')
def person_shape(w):
    w.catalog.updateProduct('prd-1', owner='alice')
    was = w.catalog.truth()
    e, _ = w.do('catalog', 'updateProduct', productId='prd-1', owner='bob')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.catalog.truth(), was)


@scenario('Edits', 'The edit calls a field by another name than the read')
def renamed_field(w):
    was = w.catalog.truth()
    e, _ = w.do('catalog', 'setStatus', productId='prd-1', state='hidden')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.catalog.truth(), was)


@scenario('Edits', 'Names that never pair up, declared in connections.json')
def declared(w):
    was = w.records.truth()
    e, _ = w.do('records', 'commit', record='acme', phone='9999')
    r = w.undo(e, approve=False)   # a person already wrote the rule, so no approval is asked for
    same(r[e], CONFIRMED, 'report'); same(w.records.truth(), was)


@scenario('Edits', 'An edit that asked for something the app never shows')
def invisible_argument(w):
    was = w.catalog.truth()
    e, _ = w.do('catalog', 'updateProduct', productId='prd-1', price=1, notify=True)
    r = w.undo(e)
    same(r[e], PARTIAL, 'report'); same('notify' in (r.evidence(e) or ''), True, 'report names it'); same(w.catalog.truth(), was)


@scenario('Edits', 'A relative change (stock moved by 5) is not simply repeated')
def relative(w):
    e, _ = w.do('catalog', 'adjustStock', productId='prd-1', delta=5)
    r = w.undo(e)
    same(r[e], UNSUPPORTED, 'report'); same(w.catalog.times('adjustStock'), 1, 'calls'); same(w.catalog.products['prd-1']['stock'], 15)


@scenario('Edits', 'A move between lists, replied to in plain words')
def moved(w):
    was = w.board.truth()
    e, _ = w.do('board', 'move_card', card_id='crd-1', list='Done')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.board.truth(), was)


@scenario('Edits', 'A draft rewritten')
def draft(w):
    was = w.mail.truth()
    e, _ = w.do('mail', 'update_draft', draftId='dr-1', body='WRONG')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.mail.truth(), was)


@scenario('Edits', 'A secret: never stored, so not put back, and the report says so')
def secret(w):
    e, _ = w.do('board', 'update_card', card_id='crd-1', note='WRONG', api_token='zzz999')
    r = w.undo(e)
    stored = str(w.s.effects(w.sid)) + str(w.s.state(w.sid)['events'])
    same([x for x in ('abc123', 'zzz999') if x in stored], [], 'secrets on record')
    same(r[e], PARTIAL, 'report'); same('api_token' in r.evidence(e), True, 'report names it')
    same((w.board.cards['crd-1']['note'], w.board.cards['crd-1']['api_token']), ('n', 'zzz999'))


@scenario('Edits', 'Undone twice: the second time does nothing')
def twice(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    w.undo(e); w.undo(e)
    same(w.tracker.truth(), was); same(w.tracker.times('update_ticket'), 2, 'calls')


@scenario('No matching tool', 'A step with no obvious opposite, reversed by an AI proposal a person approved')
def ai_proposal(w):
    class Proposes:
        def propose(self, effect, tools):
            same(effect['before']['phase'], 'draft', 'what the model is shown')
            return {'tool': 'transition', 'args': {'card_id': '{{args.card_id}}', 'verb': 'withdraw'}, 'check': None, 'rationale': 'r'}
    w.board.TOOLS = copy.deepcopy(w.board.TOOLS)
    w.board.TOOLS[2]['inputSchema']['properties']['verb']['enum'] = ['publish', 'withdraw']
    was, w.planner.ai = w.board.truth(), Proposes()
    e, _ = w.do('board', 'transition', card_id='crd-1', verb='publish')
    r = w.undo(e)
    same(r.plan['steps'][0]['needs_approval'], True, 'a person approves it')
    same(r[e], CONFIRMED, 'report'); same(w.board.truth(), was)


@scenario('No matching tool', 'An AI proposal that does the wrong thing is caught by reading back')
def ai_wrong(w):
    class Wrong:
        def propose(self, effect, tools):
            return {'tool': 'update_card', 'args': {'card_id': '{{args.card_id}}', 'note': '{{before.phase}}'}, 'check': None, 'rationale': 'r'}
    w.planner.ai = Wrong()
    e, _ = w.do('board', 'transition', card_id='crd-1', verb='publish')
    same(w.undo(e)[e], FAILED, 'report')


@scenario('No matching tool', 'An AI proposal that would repeat the action is refused')
def ai_repeat(w):
    class Repeats:
        def propose(self, effect, tools):
            return {'tool': 'transition', 'args': {'card_id': '{{args.card_id}}', 'verb': '{{args.verb}}'}, 'check': None, 'rationale': 'r'}
    w.planner.ai = Repeats()
    e, _ = w.do('board', 'transition', card_id='crd-1', verb='publish')
    same(w.undo(e)[e], UNSUPPORTED, 'report'); same(w.board.times('transition'), 1, 'calls')


@scenario('No matching tool', 'A step with no way back says so')
def no_way_back(w):
    e, _ = w.do('board', 'transition', card_id='crd-1', verb='publish')
    r = w.undo(e)
    same(r[e], UNSUPPORTED, 'report'); same(w.board.cards['crd-1']['phase'], 'live')


@scenario('No matching tool', 'A save that made something new')
def upsert(w):
    e, _ = w.do('board', 'save_card', card_id='crd-9', note='x')
    r = w.undo(e)
    same(r[e], UNSUPPORTED, 'report'); same('crd-9' in w.board.cards, True)


# -- creates, deletes, pairs -----------------------------------------------------------------------------------------------
@scenario('Creates and deletes', 'Something created')
def created(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'create_ticket', title='Oops')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Creates and deletes', 'Created, then edited, both undone')
def created_edited(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'create_ticket', title='Oops')
    w.do('tracker', 'update_ticket', id='TCK-3', title='Oops again')
    r = w.undo()
    same(set(r.states.values()), {CONFIRMED}, 'report'); same(w.tracker.truth(), was)


@scenario('Creates and deletes', 'Deleted, and the app has a bin')
def deleted_with_bin(w):
    was = w.wiki.truth()
    e, _ = w.do('wiki', 'wiki-trash-page', page_id='pg-100')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.wiki.truth(), was)


@scenario('Creates and deletes', 'Deleted for good: recreated, and reported as partial')
def deleted_for_good(w):
    was = w.tracker.truth()['TCK-1']
    e, _ = w.do('tracker', 'delete_ticket', id='TCK-1')
    r = w.undo(e)
    same(r[e], PARTIAL, 'report'); same('TCK-3' in r.evidence(e), True, 'report names the new id')
    now = w.tracker.truth()
    same('TCK-1' in now, False); same({**now['TCK-3'], 'id': 'TCK-1'}, was)


@scenario('Creates and deletes', 'Edited, then deleted, both undone')
def edited_deleted(w):
    was = w.tracker.truth()['TCK-1']
    e1, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    e2, _ = w.do('tracker', 'delete_ticket', id='TCK-1')
    r = w.undo()
    same((r[e2], r[e1]), (PARTIAL, CONFIRMED), 'report'); same({**w.tracker.truth()['TCK-3'], 'id': 'TCK-1'}, was)


@scenario('Creates and deletes', 'Created and deleted by the agent: left alone')
def created_deleted(w):
    was = w.tracker.truth()
    w.do('tracker', 'create_ticket', title='Temp')
    w.do('tracker', 'delete_ticket', id='TCK-3')
    r = w.undo()
    same(set(r.states.values()), {'Nothing to undo'}, 'report'); same(w.tracker.truth(), was)


@scenario('Paired actions', 'A label added')
def label_added(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'add_label', id='TCK-1', label='urgent')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Paired actions', 'A label that was already there stays')
def label_already_there(w):
    w.tracker.add_label('TCK-1', 'urgent')
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'add_label', id='TCK-1', label='urgent')
    r = w.undo(e)
    same(r[e], 'Nothing to undo', 'report'); same(w.tracker.truth(), was)


@scenario('Paired actions', 'An item archived')
def archived(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'archive_ticket', id='TCK-1')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Paired actions', 'Reassigned from Alice to Bob goes back to Alice')
def reassigned(w):
    w.tracker.assign_ticket('TCK-1', 'alice')
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'assign_ticket', id='TCK-1', assignee='bob')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Paired actions', 'Closed, with no reopen tool: the edit tool puts it back')
def closed(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'close_ticket', id='TCK-1')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.tracker.truth(), was)


@scenario('Paired actions', 'A message put in the bin, where the bin is a label')
def soft_delete(w):
    was = w.mail.truth()
    e, _ = w.do('mail', 'trash_message', messageId='msg-1')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report'); same(w.mail.truth(), was)


# -- files changed by shell commands ---
@scenario('Shell commands', 'A file rewritten')
def shell_edit(w):
    was = w.computer.truth()
    e, _ = w.shell('echo WRONG > docs/plan.txt', lambda r: (r / 'docs' / 'plan.txt').write_bytes(b'WRONG\n'))
    same(w.undo(e)[e], CONFIRMED, 'report'); same(w.computer.truth(), was)


@scenario('Shell commands', 'A whole folder deleted')
def shell_rm(w):
    was = w.computer.truth()
    e, _ = w.shell('rm -rf docs photo.bin', lambda r: (shutil.rmtree(r / 'docs'), (r / 'photo.bin').unlink()))
    same(w.computer.truth(), {}, 'gone')
    same(w.undo(e)[e], CONFIRMED, 'report'); same(w.computer.truth(), was)


@scenario('Shell commands', 'New folders and files made')
def shell_make(w):
    was = w.computer.truth()

    def make(r):
        (r / 'out' / 'deep').mkdir(parents=True)
        (r / 'out' / 'deep' / 'x.txt').write_text('x')
    e, _ = w.shell('mkdir -p out/deep && echo x > out/deep/x.txt', make)
    same(w.undo(e)[e], CONFIRMED, 'report'); same(w.computer.truth(), was)


@scenario('Shell commands', 'A folder renamed')
def shell_mv(w):
    was = w.computer.truth()
    e, _ = w.shell('mv docs papers', lambda r: (r / 'docs').rename(r / 'papers'))
    same(w.undo(e)[e], CONFIRMED, 'report'); same(w.computer.truth(), was)


@scenario('Shell commands', 'A script that changed files and may have done more: files come back, the report says only files')
def shell_script(w):
    was = w.computer.truth()
    e, _ = w.shell('python3 build.py', lambda r: (r / 'photo.bin').write_bytes(b'x'))
    r = w.undo(e)
    same(r[e], PARTIAL, 'report'); same('only files' in r.evidence(e), True, 'says so'); same(w.computer.truth(), was)


@scenario('Shell commands', 'A command that only used the network: kept, and nothing is claimed')
def shell_network(w):
    e, _ = w.shell('curl -X POST https://example.com/order')
    same(w.undo(e)[e], IRREVERSIBLE, 'report')


@scenario('Shell commands', 'Someone edited the file since: left alone')
def shell_conflict(w):
    e, _ = w.shell('echo WRONG > docs/plan.txt', lambda r: (r / 'docs' / 'plan.txt').write_bytes(b'WRONG\n'))
    (w.computer.root / 'docs' / 'plan.txt').write_bytes(b'A person wrote this\n')
    same(w.undo(e)[e], CONFLICT, 'report'); same(w.computer.truth()['docs/plan.txt'], b'A person wrote this\n')


@scenario('Shell commands', 'Someone put a new file in the folder the command made: their file stays')
def shell_new_neighbour(w):
    e, _ = w.shell('mkdir out', lambda r: (r / 'out').mkdir())
    (w.computer.root / 'out' / 'theirs.txt').write_bytes(b'keep me')
    r = w.undo(e)
    same(r[e] == CONFIRMED, False, 'not claimed'); same(w.computer.truth()['out/theirs.txt'], b'keep me')


@scenario('Shell commands', 'Three commands on one file, all undone')
def shell_chain(w):
    was = w.computer.truth()
    for n in range(3):
        w.shell(f'echo {n} > docs/plan.txt', lambda r, n=n: (r / 'docs' / 'plan.txt').write_bytes(b'%d\n' % n))
    r = w.undo()
    same(set(r.states.values()), {CONFIRMED}, 'report'); same(w.computer.truth(), was)


@scenario('Shell commands', 'A folder of installed packages deleted: the rest comes back, the report names what did not')
def shell_packages(w):
    (w.computer.root / 'app' / 'node_modules').mkdir(parents=True)
    (w.computer.root / 'app' / 'node_modules' / 'lib.js').write_text('x')
    (w.computer.root / 'app' / 'main.js').write_text('main')
    e, _ = w.shell('rm -rf app', lambda r: shutil.rmtree(r / 'app'))
    r = w.undo(e)
    same(r[e], PARTIAL, 'report'); same('node_modules' in r.evidence(e), True, 'names it')
    same((w.computer.root / 'app' / 'main.js').read_text(), 'main')


@scenario('Shell commands', 'Undo one command: later commands on other files stay')
def shell_only_one(w):
    a, _ = w.shell('rm photo.bin', lambda r: (r / 'photo.bin').unlink())
    b, _ = w.shell('echo new > docs/plan.txt', lambda r: (r / 'docs' / 'plan.txt').write_bytes(b'new\n'))
    w.shell('curl https://example.com')
    r = w.undo(a)
    same(r.states, {a: CONFIRMED}, 'report'); same((w.computer.root / 'photo.bin').exists(), True)
    same(w.computer.truth()['docs/plan.txt'], b'new\n')


@scenario('Shell commands', 'Files and apps in one task, all undone together')
def shell_and_apps(w):
    files, tickets = w.computer.truth(), w.tracker.truth()
    a, _ = w.shell('rm photo.bin', lambda r: (r / 'photo.bin').unlink())
    b, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    r = w.undo()
    same((r[a], r[b]), (CONFIRMED, CONFIRMED), 'report'); same((w.computer.truth(), w.tracker.truth()), (files, tickets))


@scenario('Shell commands', 'The computer has no Python: the command still runs, nothing is claimed')
def shell_no_python(w):
    w.computer.no_python = True
    e, reply = w.shell('rm photo.bin', lambda r: (r / 'photo.bin').unlink())
    same(reply['isError'], False, 'the agent is not disturbed'); same(w.undo(e)[e], IRREVERSIBLE, 'report')


@scenario('Shell commands', 'The undo of a script timed out after landing: the retry still says partly')
def shell_retry_partial(w):
    was = w.computer.truth()
    e, _ = w.shell('python3 build.py', lambda r: (r / 'photo.bin').write_bytes(b'x'))
    original, calls = w.computer.call_tool, []

    def lose_restore(name, args):
        out = original(name, args)
        calls.append(name)
        if len(calls) == 2:
            raise TimeoutError('timed out')
        return out
    w.computer.call_tool = lose_restore
    w.undo(e)
    w.computer.call_tool = original
    same(w.computer.truth(), was); same(w.undo(e)[e], PARTIAL, 'report')


# -- the agent asks ---
@scenario('Asked by the agent', 'The agent asks, a person approves, the agent repeats the call')
def agent_asks(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    first, _ = w.ask('request_undo', actions=[e])
    same(first['state'], 'waiting for approval'); same(w.tracker.truth() == was, False, 'nothing ran yet')
    w.gate.approve(w.sid, next(x['id'] for x in w.s.effects(w.sid) if x['status'] == 'awaiting_approval'), 'approve')
    done, _ = w.ask('request_undo', actions=[e])
    same(done['state'], CONFIRMED, 'report'); same(w.tracker.truth(), was)


# -- bulk ------------------------------------------------------------------------------------------------------------------
@scenario('Bulk', 'Twenty edits, one undone')
def bulk_one(w):
    ids = [w.do('catalog', 'updateProduct', productId=f'prd-{n}', price=1)[0] for n in range(1, 21)]
    r = w.undo(ids[4])
    same((len(r.states), r[ids[4]]), (1, CONFIRMED), 'report')
    same([p['price'] for p in list(w.catalog.products.values())[:20]], [1, 1, 1, 1, 5.0] + [1] * 15)


@scenario('Bulk', 'Ten emails archived and two sent: ten come back, two stay sent')
def ten_and_two(w):
    was = w.mail.truth()
    ids = [w.do('mail', 'unlabel_message', messageId=f'msg-{n}', labelIds=['INBOX'])[0] for n in range(1, 11)]
    sent = [w.do('outbox', 'send_email', to=f'{n}@example.com', text='Following up')[0] for n in range(2)]
    same(all(m['labelIds'] == [] for m in w.mail.messages.values()), True, 'archived')
    r = w.undo()
    same([r[e] for e in ids + sent], [CONFIRMED] * 10 + [IRREVERSIBLE] * 2, 'report')
    same(w.mail.truth(), was); same(len(w.outbox.sent), 2)


@scenario('Bulk', 'Ten edits, one changed by someone else: the other nine come back')
def bulk_conflict(w):
    ids = [w.do('catalog', 'updateProduct', productId=f'prd-{n}', price=1)[0] for n in range(1, 11)]
    w.catalog.updateProduct('prd-5', price=77)
    r = w.undo()
    same([r[e] for e in ids], [CONFIRMED] * 4 + [CONFLICT] + [CONFIRMED] * 5, 'report')
    same([w.catalog.products[f'prd-{n}']['price'] for n in (1, 4, 5, 6, 10)], [349.0, 4.0, 77, 6.0, 10.0])


@scenario('Bulk', 'Twenty edits, all undone')
def bulk_all(w):
    was = w.catalog.truth()
    for n in range(1, 21):
        w.do('catalog', 'updateProduct', productId=f'prd-{n}', price=1)
    r = w.undo()
    same((len(r.states), set(r.states.values())), (20, {CONFIRMED}), 'report'); same(w.catalog.truth(), was)


# -- other people ------------------------------------------------------------------------------------------------------------
@scenario('Other people', 'Someone changed the same field since: undo stops')
def conflict(w):
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    w.tracker.update_ticket('TCK-1', title='Fixed by Ana')
    r = w.undo(e)
    same(r[e], CONFLICT, 'report'); same(w.tracker.tickets['TCK-1']['title'], 'Fixed by Ana')


@scenario('Other people', 'Someone changed a different field since: it survives')
def other_field(w):
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    w.tracker.update_ticket('TCK-1', body='More detail from Ana')
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report')
    same((w.tracker.tickets['TCK-1']['title'], w.tracker.tickets['TCK-1']['body']), ('Printer jam', 'More detail from Ana'))


@scenario('Other people', 'A customer ordered at the wrong price: the order survives')
def order_survives(w):
    e, _ = w.do('catalog', 'updateProduct', productId='prd-1', price=34.9)
    w.catalog.orders.append(('Ana', 'prd-1', 34.9)); w.catalog.products['prd-1']['stock'] -= 1
    r = w.undo(e)
    same(r[e], CONFIRMED, 'report')
    same((w.catalog.products['prd-1']['price'], w.catalog.products['prd-1']['stock'], len(w.catalog.orders)), (349.0, 9, 1))


@scenario('Other people', 'Someone edited what the agent created: not deleted')
def created_then_touched(w):
    e, _ = w.do('tracker', 'create_ticket', title='Oops')
    w.tracker.update_ticket('TCK-3', body='Useful notes from Ana')
    r = w.undo(e)
    same(r[e], CONFLICT, 'report'); same('TCK-3' in w.tracker.tickets, True)


# -- irreversible, mixed ------------------------------------------------------------------------------------------------------
@scenario('Irreversible', 'An email is kept, listed and never sent again')
def email(w):
    e, _ = w.do('outbox', 'send_email', to='a@example.com', text='hi')
    r = w.undo(e)
    same(r[e], IRREVERSIBLE, 'report'); same(len(w.outbox.sent), 1)


@scenario('Irreversible', 'A payment waits for a person, then is kept')
def payment(w):
    e, reply = w.do('outbox', 'pay_invoice', invoice='INV-1', amount=5)
    same((reply['isError'], w.outbox.paid), (True, []), 'held for approval')
    w.gate.approve(w.sid, e, 'approve')
    paid, _ = w.do('outbox', 'pay_invoice', invoice='INV-1', amount=5)
    r = w.undo(paid)
    same(r[paid], IRREVERSIBLE, 'report'); same(len(w.outbox.paid), 1)


@scenario('Mixed', 'Edit, email about it, edit: both edits undone, the email kept')
def mixed(w):
    was = w.tracker.truth()
    a, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    m, _ = w.do('outbox', 'send_email', to='a@example.com', text='TCK-1 was renamed')
    b, _ = w.do('tracker', 'update_ticket', id='TCK-2', status='closed')
    r = w.undo()
    same((r[a], r[m], r[b]), (CONFIRMED, IRREVERSIBLE, CONFIRMED), 'report'); same(w.tracker.truth(), was); same(len(w.outbox.sent), 1)


# -- failures ------------------------------------------------------------------------------------------------------------------
@scenario('Failures', 'The app is down during the undo, then comes back')
def app_down(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    w.tracker.down = True
    r = w.undo(e)
    same(r[e], UNCERTAIN, 'report'); same(w.tracker.tickets['TCK-1']['title'], 'WRONG')
    w.tracker.down = False
    same(w.undo(e)[e], CONFIRMED, 'second try'); same(w.tracker.truth(), was)


@scenario('Failures', 'The agent\'s call times out: undo waits until the outcome is known')
def timed_out(w):
    w.tracker.lose_next_reply = False
    original = w.tracker.call_tool

    def lose(name, args):
        out = original(name, args)
        if name == 'update_ticket' and not getattr(w, 'lost', False):
            w.lost = True
            raise TimeoutError()
        return out
    w.tracker.call_tool = lose
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    r = w.undo(e)
    same(r.run['state'], 'Blocked', 'report'); same(w.tracker.times('update_ticket'), 1, 'calls')


@scenario('Failures', 'The read fails: the agent is not held up, and nothing is claimed')
def read_fails(w):
    w.tracker.reads_fail = True
    e, reply = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    same((reply['isError'], w.tracker.tickets['TCK-1']['title']), (False, 'WRONG'), 'the edit went through')
    r = w.undo(e)
    same(r[e], UNSUPPORTED, 'report'); same(w.tracker.tickets['TCK-1']['title'], 'WRONG')


@scenario('Failures', 'The app goes down right after the edit')
def down_after(w):
    original = w.tracker.call_tool

    def then_down(name, args):
        out = original(name, args)
        w.tracker.down = w.tracker.down or name == 'update_ticket'
        return out
    w.tracker.call_tool = then_down
    e, reply = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    same(reply['isError'], False, 'the agent is told its edit worked')
    r = w.undo(e)
    same(r[e], UNSUPPORTED, 'report')


@scenario('Failures', 'The undo itself times out after landing: the retry checks first and writes nothing twice')
def undo_times_out(w):
    was = w.tracker.truth()
    e, _ = w.do('tracker', 'update_ticket', id='TCK-1', title='WRONG')
    w.tracker.lose_next_reply, original = False, w.tracker.call_tool

    def lose_write(name, args):
        out = original(name, args)
        if name == 'update_ticket':
            w.tracker.call_tool = original
            raise TimeoutError('timed out')
        return out
    w.tracker.call_tool = lose_write
    first = w.undo(e)
    same(first[e] in (FAILED, UNCERTAIN), True, 'first report')
    same(w.undo(e)[e], CONFIRMED, 'second report'); same(w.tracker.truth(), was); same(w.tracker.times('update_ticket'), 2, 'calls')


@scenario('Failures', 'The app refuses the edit: there is nothing to undo')
def refused(w):
    was = w.tracker.truth()
    e, reply = w.do('tracker', 'update_ticket', id='TCK-99', title='x')
    r = w.undo()
    same(reply['isError'], True); same(r.run['state'] == 'Blocked', False, 'one refused call does not block the rest'); same(w.tracker.truth(), was)


def run(fn):
    w = World()
    try:
        fn(w)
    finally:
        w.close()


class Scenarios(unittest.TestCase):
    def test_titles_are_unique(self):
        self.assertEqual(len({(g, t) for g, t, _ in SCENARIOS}), len(SCENARIOS))


def _test(fn):
    def test(self):
        try:
            run(fn)
        except Check as error:
            self.fail(str(error))
    return test


for _group, _title, _fn in SCENARIOS:
    _made = _test(_fn)
    _made.__doc__ = f'{_group}: {_title}'
    setattr(Scenarios, 'test_' + _fn.__name__, _made)


def table():
    rows, passed = [], 0
    for group, title, fn in SCENARIOS:
        try:
            run(fn)
            rows.append((group, title, 'yes', '')); passed += 1
        except Exception as error:
            rows.append((group, title, 'NO', f'{type(error).__name__}: {error}'[:150]))
    print('| Group | Scenario | Handled correctly | Why not |\n|---|---|---|---|')
    for r in rows:
        print('| ' + ' | '.join(x.replace('|', '/') for x in r) + ' |')
    print(f'\n{passed} of {len(rows)} scenarios handled correctly')


if __name__ == '__main__':
    table()
