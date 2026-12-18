"""Small pretend apps behind the MCP client interface, each with its own naming style and data shape.

They differ on purpose: an undo that only works for one app's habits fails on the others. `truth()` is the app's own data,
read directly and never through Time Machine, so it is the independent evidence the scenarios compare against."""
import copy
import itertools
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def ok(value='ok'):
    return {'content': [{'type': 'text', 'text': value if isinstance(value, str) else json.dumps(value)}], 'isError': False}


def fail(message):
    return {'content': [{'type': 'text', 'text': message}], 'isError': True}


def tool(name, props, required=(), read_only=None, destructive=None):
    kinds = {'s': 'string', 'n': 'number', 'b': 'boolean'}
    schema = {}
    for p in props:
        p, _, kind = p.partition(':')
        schema[p] = ({'type': 'array', 'items': {'type': 'string'}} if kind == 'list' else {'type': 'object'} if kind == 'obj'
                     else {'type': kinds.get(kind or 's', 'string')})
    meta = {'name': name, 'inputSchema': {'type': 'object', 'properties': schema, 'required': list(required)}}
    hints = {k: v for k, v in (('readOnlyHint', read_only), ('destructiveHint', destructive)) if v is not None}
    return {**meta, 'annotations': hints} if hints else meta


class App:
    """Dispatches a tool call to a method; can be taken down, or made to fail its reads."""
    server_info = {'version': '1'}
    reads = ()

    def __init__(self):
        self.calls, self.down, self.reads_fail, self.lose_next_reply = [], False, False, False
        self.tick, self.ids = itertools.count(1), itertools.count(1)

    def list_tools(self):
        return self.TOOLS

    def call_tool(self, name, args):
        self.calls.append((name, copy.deepcopy(args)))
        if self.down:
            raise OSError('connection reset')
        if self.reads_fail and name in self.reads:
            return fail('Internal error')
        method = getattr(self, name.replace('-', '_'), None)
        if method is None:
            return fail('Unknown tool ' + name)
        out = method(**copy.deepcopy(args))
        if self.lose_next_reply:
            self.lose_next_reply = False
            raise TimeoutError()
        return out

    def times(self, name):
        return sum(1 for n, _ in self.calls if n == name)


class Tracker(App):
    """snake_case names, flat tickets, an updated_at stamp, and no way to restore a deleted ticket."""
    reads = ('get_ticket',)
    TOOLS = [tool('get_ticket', ['id'], ['id']), tool('list_tickets', []),
             tool('create_ticket', ['title', 'body', 'status', 'labels:list'], ['title']),
             tool('update_ticket', ['id', 'title', 'body', 'status', 'assignee'], ['id']),
             tool('delete_ticket', ['id'], ['id']),
             tool('add_label', ['id', 'label'], ['id', 'label']), tool('remove_label', ['id', 'label'], ['id', 'label']),
             tool('archive_ticket', ['id'], ['id']), tool('unarchive_ticket', ['id'], ['id']),
             tool('assign_ticket', ['id', 'assignee'], ['id', 'assignee']), tool('close_ticket', ['id'], ['id']),
             tool('add_comment', ['ticket_id', 'text'], ['ticket_id', 'text'])]

    def __init__(self):
        super().__init__()
        self.tickets = {}
        for title in ('Printer jam', 'Slow login'):
            self._new(title=title, body='As reported')

    def _new(self, **fields):
        tid = f'TCK-{next(self.ids)}'
        self.tickets[tid] = {'id': tid, 'title': '', 'body': '', 'status': 'open', 'assignee': None, 'archived': False,
                             'labels': [], 'comment_count': 0, 'updated_at': next(self.tick), **fields}
        return self.tickets[tid]

    def _edit(self, id, **fields):
        if id not in self.tickets:
            return fail(f'Ticket {id} not found')
        self.tickets[id].update(fields, updated_at=next(self.tick))
        return ok(self.tickets[id])

    def get_ticket(self, id):
        return ok(self.tickets[id]) if id in self.tickets else fail(f'Ticket {id} not found')

    def list_tickets(self):
        return ok({'tickets': list(self.tickets.values())})

    def create_ticket(self, **fields):
        return ok(self._new(**fields))

    def update_ticket(self, id, **fields):
        return self._edit(id, **fields)

    def delete_ticket(self, id):
        return ok({'deleted': True}) if self.tickets.pop(id, None) else fail(f'Ticket {id} not found')

    def add_label(self, id, label):
        have = self.tickets[id]['labels']
        return self._edit(id, labels=have if label in have else have + [label])

    def remove_label(self, id, label):
        return self._edit(id, labels=[x for x in self.tickets[id]['labels'] if x != label])

    def archive_ticket(self, id):
        return self._edit(id, archived=True)

    def unarchive_ticket(self, id):
        return self._edit(id, archived=False)

    def assign_ticket(self, id, assignee):
        return self._edit(id, assignee=assignee)

    def close_ticket(self, id):
        return self._edit(id, status='closed')

    def add_comment(self, ticket_id, text):
        return self._edit(ticket_id, comment_count=self.tickets[ticket_id]['comment_count'] + 1)

    def truth(self):
        return {k: {f: v for f, v in t.items() if f != 'updated_at'} for k, t in self.tickets.items()}


class Wiki(App):
    """kebab-case names with a service prefix, deeply nested properties, replies wrapped in {"page": ...}, and a bin."""
    reads = ('wiki-retrieve-page',)
    TOOLS = [tool('wiki-retrieve-page', ['page_id'], ['page_id'], read_only=True),
             tool('wiki-patch-page', ['page_id', 'properties:obj'], ['page_id']),
             tool('wiki-trash-page', ['page_id'], ['page_id']), tool('wiki-restore-page', ['page_id'], ['page_id'])]

    def __init__(self):
        super().__init__()
        self.pages = {'pg-100': {'id': 'pg-100', 'last_edited_time': 0, 'properties': {
            'Name': {'title': 'Launch plan'}, 'Stage': {'select': {'name': 'Draft', 'color': 'grey'}}, 'Budget': {'number': 500}}}}
        self.bin = {}

    def wiki_retrieve_page(self, page_id):
        return ok({'page': self.pages[page_id]}) if page_id in self.pages else fail('object_not_found: no such page')

    def wiki_patch_page(self, page_id, properties):
        page = self.pages[page_id]
        for name, value in properties.items():
            kind, inner = next(iter(value.items()))
            if kind == 'select':
                inner = {'name': inner['name'], 'color': {'Draft': 'grey', 'Final': 'green'}.get(inner['name'], 'red')}
            page['properties'][name] = {kind: inner}
        page['last_edited_time'] = next(self.tick)
        return ok({'page': page})

    def wiki_trash_page(self, page_id):
        self.bin[page_id] = self.pages.pop(page_id)
        return ok({'ok': True})

    def wiki_restore_page(self, page_id):
        self.pages[page_id] = self.bin.pop(page_id)
        return ok({'page': self.pages[page_id]})

    def truth(self):
        return {k: p['properties'] for k, p in copy.deepcopy(self.pages).items()}


class Catalog(App):
    """camelCase names, numbers, people as nested objects, and writes that take a different shape from reads."""
    reads = ('getProduct',)
    TOOLS = [tool('getProduct', ['productId'], ['productId']),
             tool('updateProduct', ['productId', 'price:n', 'name', 'owner', 'tags:list', 'notify:b'], ['productId']),
             tool('setStatus', ['productId', 'state'], ['productId', 'state']),
             tool('adjustStock', ['productId', 'delta:n'], ['productId', 'delta'])]

    def __init__(self):
        super().__init__()
        self.orders = []
        self.products = {f'prd-{n}': {'productId': f'prd-{n}', 'name': name, 'price': price, 'stock': 10, 'status': 'active', 'owner': None,
                                      'tags': [{'id': 7, 'name': 'coffee'}], 'version': 1}
                         for n, name, price in [(1, 'Espresso machine', 349.0), (2, 'Grinder', 89.0)] +
                         [(n, f'Mug {n}', float(n)) for n in range(3, 23)]}

    def _edit(self, productId, **fields):
        p = self.products[productId]
        p.update(fields, version=p['version'] + 1)
        return ok(p)

    def getProduct(self, productId):
        return ok(self.products[productId]) if productId in self.products else fail('404 product does not exist')

    def updateProduct(self, productId, notify=False, **fields):
        if 'owner' in fields:
            fields['owner'] = {'login': fields['owner'], 'id': len(fields['owner'])} if fields['owner'] else None
        if 'tags' in fields:
            fields['tags'] = [{'id': 7 if t == 'coffee' else len(t), 'name': t} for t in fields['tags']]
        return self._edit(productId, **fields)

    def setStatus(self, productId, state):
        return self._edit(productId, status=state)

    def adjustStock(self, productId, delta):
        return self._edit(productId, stock=self.products[productId]['stock'] + delta)

    def truth(self):
        return {'products': {k: {f: v for f, v in p.items() if f != 'version'} for k, p in copy.deepcopy(self.products).items()},
                'orders': list(self.orders)}


class Mailbox(App):
    """Shaped like a real mail tool: label and unlabel, trash and untrash, drafts, ids in camelCase."""
    reads = ('get_message', 'get_draft')
    TOOLS = [tool('get_message', ['messageId'], ['messageId']), tool('search_threads', ['query']),
             tool('label_message', ['messageId', 'labelIds:list'], ['messageId', 'labelIds']),
             tool('unlabel_message', ['messageId', 'labelIds:list'], ['messageId', 'labelIds']),
             tool('trash_message', ['messageId'], ['messageId']), tool('untrash_message', ['messageId'], ['messageId']),
             tool('get_draft', ['draftId'], ['draftId']), tool('update_draft', ['draftId', 'subject', 'body'], ['draftId'])]

    def __init__(self):
        super().__init__()
        self.messages = {f'msg-{n}': {'id': f'msg-{n}', 'labelIds': ['INBOX'], 'subject': f'Offer {n}'} for n in range(1, 11)}
        self.drafts = {'dr-1': {'id': 'dr-1', 'message': {'subject': 'Hello', 'body': 'First version'}}}

    def get_message(self, messageId):
        return ok(self.messages[messageId]) if messageId in self.messages else fail('Requested entity was not found.')

    def label_message(self, messageId, labelIds):
        m = self.messages[messageId]
        m['labelIds'] = m['labelIds'] + [x for x in labelIds if x not in m['labelIds']]
        return ok({})

    def unlabel_message(self, messageId, labelIds):
        m = self.messages[messageId]
        m['labelIds'] = [x for x in m['labelIds'] if x not in labelIds]
        return ok({})

    def trash_message(self, messageId):
        return self.label_message(messageId, ['TRASH'])

    def untrash_message(self, messageId):
        return self.unlabel_message(messageId, ['TRASH'])

    def get_draft(self, draftId):
        return ok(self.drafts[draftId])

    def update_draft(self, draftId, **fields):
        self.drafts[draftId]['message'].update(fields)
        return ok({'id': draftId})

    def truth(self):
        return copy.deepcopy({'messages': self.messages, 'drafts': self.drafts})


class Board(App):
    """Awkward on purpose: a move tool with no sibling, replies in plain sentences, an upsert, and a secret field."""
    reads = ('get_card',)
    TOOLS = [tool('get_card', ['card_id'], ['card_id']), tool('move_card', ['card_id', 'list'], ['card_id', 'list']),
             tool('transition', ['card_id', 'verb'], ['card_id', 'verb']), tool('save_card', ['card_id', 'note'], ['card_id']),
             tool('update_card', ['card_id', 'note', 'api_token'], ['card_id']), tool('read_manual', ['page:n'], ['page'])]

    def __init__(self):
        super().__init__()
        self.cards = {'crd-1': {'card_id': 'crd-1', 'list_name': 'To do', 'note': 'n', 'phase': 'draft', 'api_token': 'abc123'}}

    def get_card(self, card_id):
        return ok(self.cards[card_id]) if card_id in self.cards else fail('No such card')

    def move_card(self, card_id, list):
        self.cards[card_id]['list_name'] = list
        return ok('Moved!')

    def transition(self, card_id, verb):
        self.cards[card_id]['phase'] = {'publish': 'live', 'withdraw': 'draft'}[verb]
        return ok('Done.')

    def save_card(self, card_id, note=''):
        self.cards.setdefault(card_id, {'card_id': card_id, 'list_name': 'To do', 'phase': 'draft', 'api_token': ''})['note'] = note
        return ok('Saved')

    def update_card(self, card_id, **fields):
        self.cards[card_id].update(fields)
        return ok('Saved')

    def truth(self):
        return copy.deepcopy(self.cards)


class Computer(App):
    """A stand-in for a Maritime computer: run_shell runs Time Machine's own script for real, in a temporary folder.
    The agent's commands are given as Python functions, so the scenarios need no particular shell."""
    TOOLS = [tool('run_shell', ['computer_id', 'command'], ['computer_id', 'command'])]

    def __init__(self):
        super().__init__()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / 'data'
        (self.root / 'docs').mkdir(parents=True)
        (self.root / 'docs' / 'plan.txt').write_bytes(b'The plan\n')
        (self.root / 'photo.bin').write_bytes(bytes(range(256)))
        self.does, self.no_python = {}, False

    def run_shell(self, computer_id, command):
        out = {'exit_code': 0, 'stdout': '', 'stderr': ''}
        if command.startswith('python3 -c "import base64,zlib'):
            if self.no_python:
                return ok({**out, 'exit_code': 127, 'stderr': 'python3: command not found'})
            run = subprocess.run([sys.executable, '-c', command[len('python3 -c "'):-1]], capture_output=True, text=True)
            return ok({**out, 'exit_code': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr})
        if command in self.does:
            self.does[command](self.root)
        return ok(out)

    def truth(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() if p.is_file() else None
                for p in sorted(self.root.rglob('*')) if '.time-machine' not in p.parts}


class Records(App):
    """One write tool for everything, named so that nothing pairs up: it needs an entry in connections.json."""
    reads = ('record_lookup',)
    TOOLS = [tool('record_lookup', ['key'], ['key']), tool('commit', ['record', 'phone', 'plan'], ['record'])]
    RECOVER = {'commit': {'read': {'tool': 'record_lookup', 'args': {'key': '{{args.record}}'}},
                          'write': {'tool': 'commit', 'args': {'record': '{{args.record}}', 'phone': '{{before.phone}}',
                                                               'plan': '{{before.plan}}'}}}}

    def __init__(self):
        super().__init__()
        self.rows = {'acme': {'phone': '0100', 'plan': 'basic'}}

    def record_lookup(self, key):
        return ok(self.rows[key]) if key in self.rows else fail('not found')

    def commit(self, record, **fields):
        self.rows[record].update(fields)
        return ok({'saved': True})

    def truth(self):
        return copy.deepcopy(self.rows)


class Outbox(App):
    """The outside world: what leaves here cannot be taken back."""
    TOOLS = [tool('send_email', ['to', 'text'], ['to', 'text']), tool('pay_invoice', ['invoice', 'amount:n'], ['invoice', 'amount'])]

    def __init__(self):
        super().__init__()
        self.sent, self.paid = [], []

    def send_email(self, to, text):
        self.sent.append((to, text))
        return ok({'id': f'msg-{len(self.sent)}'})

    def pay_invoice(self, invoice, amount):
        self.paid.append((invoice, amount))
        return ok({'id': f'pay-{len(self.paid)}'})

    def truth(self):
        return {'sent': list(self.sent), 'paid': list(self.paid)}
