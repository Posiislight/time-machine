"""Runs a live Maritime task step by step on its own. Dashboard/recovery plane: execution-plane modules must not import it.

Each step asks the model for ONE action. Steps that could change something outside the computer go through the Gate
(policy, intent row before dispatch, exactly-once operation key), run on the computer, and are settled against a probe
when one watches the session's target. Anything that could be irreversible, or that touches passwords, cards or
payments, is never run on the model's say-so: the agent stops and the person approves or dismisses the step.

What this can and cannot see:
- With the Northwind Supply probe, a step on the store is checked against the store's whole state (cart, sent emails,
  orders, payments). A click that sent an email is recorded as an irreversible side effect and disclosed.
- On any other site, nothing outside the computer is observed. Steps that could submit something are recorded as
  "outcome not observed" and kept on rewind; they are never shown as read-only.
- The page the browser is on is reported by the model from the address bar. Time Machine opens the target itself at
  the start, and stops or returns to it when the model reports another site, but cannot read the URL independently.
"""
import json
import re
import secrets
import threading
import time
import urllib.parse

import classifier
import page_vision
import probes
from actions import args_hash, redact
from gate import Gate
from live import Live, MaritimeError, cap_scroll
from recorder import Recorder

SAFE_ACTIONS = ('left_click', 'triple_click', 'type', 'key', 'scroll', 'open_url', 'ui_tree')
RISKY_RANK = classifier.RANK['delete']
END_STATES = ('completed', 'incomplete', 'stopped', 'failed')

SECRET_TEXT = re.compile(r'passw|passcode|\bcvv\b|\bcvc\b|\bpin\b|(?:\d[ -]?){13,19}', re.I)
# The field a step types into. Judged per step, never from the task: a task may mention a password long before anyone needs to type it.
SECRET_FIELD = re.compile(r'pass ?(?:word|code|phrase)|\bcvv\b|\bcvc\b|\bpin\b|\botp\b|\biban\b|\b(?:security|one-time|verification) code\b|'
                          r'\b(?:card|account|routing) (?:number|details)\b|\b(?:credit|debit|payment) card\b|\b(?:expiry|expiration) date\b', re.I)
PLAIN_FIELD = re.compile(r'\b(?:user ?name|user id|e-?mail|search|address bar)\b', re.I)
RISKY_EXPLANATION = re.compile(
    r'\b(?:purchase[sd]?|buy(?:ing)?|checkout|check out|pay(?:ing|ment)?|place (?:the |an? |your )?order|order now|add to cart|'
    r'send(?:ing)?|submit(?:ting)?|delete[sd]?|remove[sd]?|confirm(?:ing)? (?:the )?(?:order|booking|purchase)|book(?:ing)?|'
    r'subscribe|sign ?up|log ?in|sign ?in|password|(?:credit|debit|payment|gift) card|card (?:number|details?)|cvv)\b', re.I)
FINANCIAL = re.compile(r'\b(?:purchase|buy|checkout|check out|pay|payment|place (?:the |an? |your )?order|order now|(?:credit|debit|payment|gift) card|card (?:number|details?)|cvv)', re.I)
SENDING = re.compile(r'\b(?:send|submit|subscribe|sign ?up|post|publish)', re.I)
DELETING = re.compile(r'\b(?:delete|remove)', re.I)
# Store buttons that only edit the cart, which the store probe can restore. Matched on the exact UI label.
CART_EDIT = re.compile(r'\b(?:update quantity|set shipping|set address|apply coupon)\b', re.I)
SUBMIT = re.compile(r'\bsubmit(?:ting)?\b', re.I)
BENIGN = re.compile(r'\bsubmit(?:ting)? (?:the |this |that |these )?(?:new |updated )?(?:url|address|search|query|link|prices?|changes?|edits?|form)\b|\bcharge tax\b|\b(?:address|search) (?:bar|box)\b|'
                    r'\bremov(?:e|ing) (?:the )?focus\b|\bsuccess(?:ful)? (?:message|banner|toast)\b', re.I)
# A clause that only says what will NOT happen ("no payment or order will be placed") is a reassurance, not a plan.
NEGATION = re.compile(r"\b(?:no|not|never|nothing|none|neither|without|nor|don't|do not|won't|will not|avoid(?:ing)?|instead of|rather than|before (?:any|the) )\b", re.I)
CLAUSE = re.compile(r'[.;,!?()\n]|\s(?:but|and then|then|so)\s', re.I)
# A "finished" reply that still tells someone to do something has not finished.
PENDING = re.compile(r'\b(?:(?:you|i|we) (?:need|have|must|should|will|can) (?:to )?(?:click|press|tap|select|type|enter|submit)|'
                     r'needs? to be (?:clicked|pressed|submitted|saved|applied)|'
                     r'(?:^|[.:;]\s*)(?:click|press|tap|select|choose|type|enter|submit)\b|'
                     r'to (?:commit|save|apply|confirm|finish|complete) (?:this|the|these|it)\b|not (?:yet )?(?:been )?(?:saved|applied|updated|submitted))', re.I)
DONE_TEXT = re.compile(r'\b(?:done|finished|complete[d]?|all set|successfully|now (?:shows|set|reads))\b', re.I)
URLISH = re.compile(r'\bhttps?://[^\s"\'<>)]+', re.I)
DONE_WORDS = ('done', 'finished', 'complete', 'completed')


def looks_secret(text):
    return bool(isinstance(text, str) and SECRET_TEXT.search(text))


def fills_secret(action, explanation, label):
    """This step types into a password, card or code field. A field labelled as a plain one is judged by its label alone."""
    text = str(action.get('text') or '')
    if not (action['action'] in ('type', 'triple_click') and text) and not (action['action'] == 'key' and len(text) == 1):
        return False
    if SECRET_FIELD.search(label):
        return True
    return not PLAIN_FIELD.search(label) and bool(SECRET_FIELD.search(_affirmative(explanation)))


def _affirmative(text):
    """Each clause cut at its first negation: 'No payment will be made' drops out, 'Click Place order without paying' keeps 'Click Place order'."""
    kept = []
    for clause in CLAUSE.split(str(text or '')):
        if not clause:
            continue
        found = NEGATION.search(clause)
        kept.append(clause[:found.start()] if found else clause)
    return ' '.join(kept)


def risky_label(label):
    """The visible label of what is about to be clicked, taken as it is: a 'Place order' button is risky whatever the prose says."""
    text = BENIGN.sub(' ', str(label or ''))
    if CART_EDIT.search(text):
        text = SUBMIT.sub(' ', CART_EDIT.sub(' ', text))
    return bool(RISKY_EXPLANATION.search(text))


def looks_risky(explanation):
    text = BENIGN.sub(' ', _affirmative(explanation))
    if CART_EDIT.search(text):   # 'Submit' next to one of these labels is the cart edit; checkout, pay, purchase and card still stop
        text = SUBMIT.sub(' ', CART_EDIT.sub(' ', text))
    if RISKY_EXPLANATION.search(text):
        return True
    return any(classifier.RANK[cat] >= RISKY_RANK and rx.search(text) for rx, cat in classifier.NAME_HINTS)


def risk_category(text):
    """What a risky step would most likely do: the Gate category it is recorded under once a person approves it."""
    text = _affirmative(text)
    if FINANCIAL.search(text):
        return 'financial'
    if SENDING.search(text) or re.search(r'email|message', text, re.I):
        return 'send'
    if DELETING.search(text):
        return 'delete'
    return 'unknown'


# Judging the real action. A click is judged by the label of what it clicks, Enter by the field or button it submits; the
# model's prose counts when it says the step itself commits something, or when there is no telling label.
GENERIC_LABEL = re.compile(r'^(?:|ok(?:ay)?|yes|confirm|continue|proceed|next|done|accept|i agree|agree|finish|complete|review|apply|go|'
                           r'button|icon|arrow)$', re.I)
# Button names that commit something but are not in RISKY_EXPLANATION's words: only when the label starts with them.
COMMAND_LABEL = re.compile(r'^(?:post|publish|tweet|reply|share|invite|donate|transfer|unsubscribe|deactivate|trash|erase|empty trash|'
                           r'reserve|rsvp|(?:place|increase) (?:a |my |your )?bid|bid now|book now|(?:confirm|complete) (?:the |my |your )?(?:booking|reservation|appointment)|request to join|apply now|clear (?:all|completed|history|data))\b', re.I)
_THING = r'(?:the |this |that |these |my |your |our |his |her |their |a |an )?(?:new |selected )?'
COMMITS = re.compile(
    r'\b(?:send(?:s|ing)? (?:it\b|' + _THING + r'(?:message|e-?mail|reply|dm|tweet|post|invite|invitation|form|money|payment)\b)|'
    r'(?:to|and) (?:send|pay|buy|purchase|delete|remove|subscribe|publish|post|book|sign ?(?:in|up)|log ?in|check ?out)\b|'
    r'pay(?:ing)? (?:for|now|the|with|\$|£|€|₦)|(?:complet|confirm|authori[sz]|finali[sz])\w* ' + _THING + r'(?:purchase|payment|order|booking|deletion|transfer)\b|'
    r'plac(?:e|ing) ' + _THING + r'order\b|submit(?:s|ting)? ' + _THING + r'(?:order|payment|message|e-?mail|reply|booking|application)\b|'
    r'delet(?:e|es|ing) ' + _THING + r'\w+|sign(?:s|ing)? (?:in|up)\b|log(?:s|ging)? in\b)', re.I)
# 'to see how to sign up', 'search for how to buy a house': what the person will learn, not what the step does
INFORMATIONAL = re.compile(r'\b(?:how (?:much|to|do)|what it costs|(?:see|find(?: out)?|learn|read|view|search(?:ing)? for|look(?:ing)? (?:up|for)|information (?:on|about)|'
                           r'details (?:on|about))\b)[^.;!?\n]*', re.I)
MESSAGE_FIELD = re.compile(r'\b(?:message|reply|compose|comment|chat|tweet|post|e-?mail body|what\'s happening)\b', re.I)
SEARCH_FIELD = re.compile(r'\bsearch\b|\baddress bar\b', re.I)
PAYMENT_FIELD = re.compile(r'\b(?:payment|checkout|amount to (?:pay|send)|billing|place order)\b', re.I)
TICKING = re.compile(r'\b(?:(?:un)?tick(?:ing)?|(?:un)?check(?:ing)?(?= )(?! ?out\b)|toggl(?:e|ing)|check(?:ing)? (?:it )?off|check ?box|mark(?:ing)?\b.{0,80}\b(?:complete[d]?|done))\b', re.I)
HARD_LABEL = re.compile(r'\b(?:place (?:the |your )?order|order now|buy now|pay|checkout|check out|confirm|delete account|send|sign ?in|log ?in)\b', re.I)
LONG_LABEL = 6   # more words than this is a link or an article title, judged only by how it starts
TICK_OR_EDIT = 'tick'


def _without(text, typed_texts):
    """The text without what the agent itself typed earlier: 'Press Enter to add buy milk' buys nothing."""
    for typed in sorted((t.strip() for t in typed_texts), key=len, reverse=True):
        if len(typed.split()) > 1 or len(typed) > 8:
            text = re.sub(re.escape(typed), ' ', text, flags=re.I)
    return text


def _intent(explanation, typed_texts):
    return INFORMATIONAL.sub(' ', _without(_affirmative(explanation), typed_texts))


def _command_label(label, typed_texts):
    """Is this label a button that commits something? A to-do the agent typed or a long article title is not."""
    own = label.strip().lower() in {t.strip().lower() for t in typed_texts if len(t.split()) > 1}
    if own and not HARD_LABEL.search(label):
        return False
    if len(label.split()) > LONG_LABEL:
        label = ' '.join(label.split()[:2])
    return risky_label(label) or bool(COMMAND_LABEL.search(BENIGN.sub(' ', label).strip()))


def submits(action):
    """Enter, Return, Ctrl+S or typed text ending a line: it sends whatever form or box has the focus."""
    return action['action'] != 'left_click' and may_change(action) and action['action'] in ('key', 'type')


def risky_step(action, explanation, label, typed_texts=()):
    """Would this step itself pay, order, send, delete or sign in? Judged from the action and what it acts on."""
    if not may_change(action):   # scrolling and typing without Enter submit nothing
        return False
    label = str(label or '').strip()
    intent = _intent(explanation, typed_texts)
    commits = bool(COMMITS.search(BENIGN.sub(' ', intent)))
    if action['action'] == 'open_url':
        return commits
    if submits(action):
        if SEARCH_FIELD.search(label):   # Enter in a search box or the address bar only looks something up
            return False
        if SECRET_FIELD.search(label) or PAYMENT_FIELD.search(label):
            return True
        if MESSAGE_FIELD.search(label):
            return True
        return commits or bool(label and _command_label(label, typed_texts))
    if TICKING.search(str(explanation) + ' ' + label) and not HARD_LABEL.search(label):
        return False
    if GENERIC_LABEL.match(label):
        return commits or looks_risky(intent) or bool(label and risky_label(label))
    return commits or _command_label(label, typed_texts)


def host_of(url):
    text = str(url or '').strip()
    if not text:
        return ''
    return (urllib.parse.urlsplit(text if '//' in text else '//' + text).hostname or '').lower()


# Endings under which each name belongs to someone else: a.github.io and b.github.io are two different sites.
SHARED_SUFFIXES = frozenset(
    'github.io gitlab.io vercel.app netlify.app pages.dev workers.dev web.app firebaseapp.com herokuapp.com onrender.com fly.dev '
    'railway.app replit.app repl.co glitch.me surge.sh trycloudflare.com ngrok.io ngrok-free.app azurewebsites.net cloudfront.net '
    'amazonaws.com appspot.com run.app myshopify.com blogspot.com wordpress.com substack.com notion.site webflow.io framer.website '
    'wixsite.com squarespace.com weebly.com sharepoint.com zendesk.com atlassian.net '
    'co.uk org.uk ac.uk gov.uk me.uk com.ng org.ng edu.ng gov.ng co.za com.au net.au org.au co.nz co.in co.jp co.kr co.ke com.br com.gh '
    'com.mx com.ar com.tr com.sg com.hk com.cn'.split())


def site_of(host):
    """The name one owner registers: docs.maritime.sh -> maritime.sh, x.github.io -> x.github.io."""
    parts = host.split('.')
    if len(parts) <= 2 or all(p.isdigit() for p in parts):
        return host
    keep = 3 if '.'.join(parts[-2:]) in SHARED_SUFFIXES else 2
    return '.'.join(parts[-keep:])


def shop_of(url):
    """The Shopify store an address belongs to, or ''. admin.shopify.com is shared by every store."""
    text = str(url or '').strip().lower()
    parts = urllib.parse.urlsplit(text if '//' in text else '//' + text)
    host = parts.hostname or ''
    if host == 'admin.shopify.com':
        found = re.match(r'/store/([^/]+)', parts.path)
        return found.group(1) if found else ''
    return host[:-len('.myshopify.com')] if host.endswith('.myshopify.com') else ''


def same_site(target, url):
    """Is the address on the target's site: the same host, www or a subdomain of the same owner, or the same Shopify store."""
    here, there = host_of(url), host_of(target)
    mine, theirs = shop_of(url), shop_of(target)
    if mine and theirs:
        return mine == theirs
    if here == there:
        return True
    here, there = here.removeprefix('www.'), there.removeprefix('www.')
    if here == there:
        return True
    if here in SHARED_SUFFIXES or there in SHARED_SUFFIXES or '.' not in here or '.' not in there:
        return False
    return site_of(here) == site_of(there)


def target_from(text):
    """The first http(s) URL in a task, as the session's target, or None."""
    found = URLISH.search(str(text or ''))
    if not found:
        return None
    url = found.group(0).rstrip('.,;:')
    host = host_of(url)
    return {'url': url, 'host': host} if host else None


def may_change(action):
    """Only clicks, Enter/Return, typed newlines and opening a URL can submit something; scrolling, typing and other keys cannot."""
    kind = action['action']
    if kind in ('left_click', 'triple_click', 'open_url'):
        return True
    if kind == 'key':
        return bool(re.search(r'return|enter|ctrl\+s', str(action.get('text') or ''), re.I))
    return kind == 'type' and '\n' in str(action.get('text') or '')


class AutoRun:
    def __init__(self, sessions, control, chat, live=None, max_steps=30, step_delay=0.3, sleep=time.sleep, poll=0.5, adapters=None, gate=None):
        self.sessions, self.control, self.chat = sessions, control, chat
        self._live, self.max_steps, self.step_delay, self.sleep, self.poll = live, max_steps, step_delay, sleep, poll
        self._runs, self._threads, self._lock = {}, {}, threading.Lock()
        self.adapters = adapters or {}
        self.recorder = Recorder(sessions, self.adapters, sleep=lambda s: self.sleep(s))
        self.gate = gate or Gate(sessions, self.adapters, {}, None, sleep=lambda s: self.sleep(s), control=control)

    @property
    def live(self):
        return self._live or Live()

    # -- public ------------------------------------------------------------------------------
    def start(self, sid, task, max_steps=None):
        if not isinstance(task, str) or not task.strip():
            raise ValueError('Describe the task first')
        computer, target = self._computer(sid), self._target(sid, task)
        limit = self.max_steps if max_steps is None else max(1, min(int(max_steps), 60))
        with self._lock:
            if self._runs.get(sid, {}).get('running'):
                raise ValueError('The agent is already running on this session')
            self.control.flag(sid, 'pause_after_step', False)   # a leftover from an earlier run would stop the next undo after one step
            if computer in self.busy(exclude=sid):   # two agents on one browser act in each other's tabs (reliability audit §4.6)
                raise ValueError('Another session’s agent is running on this computer; stop it first or use another computer')
            self._runs[sid] = {'id': secrets.token_hex(6), 'running': True, 'state': 'running', 'steps': 0, 'done': False, 'reason': None,
                               'suggestion': None, 'stop': False, 'task': task.strip(), 'computer': computer, 'limit': limit,
                               'target': target, 'history': [], 'notes': [], 'effects': [], 'handled': set(), 'last': [],
                               'irreversible_labels': {}, 'warned': False, 'typed': []}
        self.sessions.record(sid, 'session_autorun_started', {'task': task.strip()[:300], 'target': target, 'run': self._runs[sid]['id']})
        self._spawn(sid, self._run, sid, True)
        return self.status(sid)

    def busy(self, exclude=None):
        """Computers an agent is running on (or waiting for approval on) right now."""
        return {run['computer'] for sid, run in list(self._runs.items())
                if sid != exclude and (run.get('running') or run.get('state') == 'awaiting_approval')}

    def stop(self, sid):
        with self._lock:
            if sid in self._runs:
                self._runs[sid]['stop'] = True
        return self.status(sid)

    def status(self, sid):
        with self._lock:
            run = self._runs.get(sid)
            if run:
                suggestion = run['suggestion']
                shown = {k: suggestion[k] for k in ('id', 'explanation', 'action', 'why', 'approvable')} if suggestion else None
                return {'running': run['running'], 'state': run['state'], 'steps': run['steps'], 'done': run['done'],
                        'reason': run['reason'], 'suggestion': shown, 'target': run['target'],
                        'needs_human': run['state'] == 'awaiting_approval' or run.get('blocked', False)}
        return self._from_history(sid)

    def approve(self, sid, suggestion_id):
        """Run the step the agent stopped for, exactly once, then let the agent carry on."""
        with self._lock:
            run = self._runs.get(sid)
            suggestion = self._pending(run, suggestion_id)
            if not suggestion['approvable']:
                raise ValueError('This step cannot be approved here: ' + suggestion['why'])
            run['handled'].add(suggestion_id)
            run.update(running=True, state='running', suggestion=None, reason=None, stop=False)
        self.sessions.record(sid, 'autorun_approved', {'suggestion': suggestion_id, 'explanation': suggestion['explanation'][:300]})
        self.chat.add(sid, 'system', 'You approved: ' + (suggestion['explanation'] or 'the suggested step')[:3800])
        self._spawn(sid, self._resume, sid, suggestion)
        return self.status(sid)

    def dismiss(self, sid, suggestion_id):
        with self._lock:
            run = self._runs.get(sid)
            suggestion = self._pending(run, suggestion_id)
            run['handled'].add(suggestion_id)
        self.sessions.record(sid, 'autorun_dismissed', {'suggestion': suggestion_id})
        self._end(sid, 'stopped', 'You declined the suggested step; nothing was run')
        return self.status(sid)

    def handback(self, sid):
        """The person did the step the agent stopped for, by hand on the computer: never run it, and let the agent carry on."""
        with self._lock:
            run = self._runs.get(sid)
            if not run or run['running'] or not (run['state'] == 'awaiting_approval' or run.get('blocked')):
                raise ValueError('The agent is not waiting for you')
            if run['computer'] in self.busy(exclude=sid):
                raise ValueError('Another session’s agent is running on this computer; stop it first')
            suggestion = run['suggestion'] or {}
            what = suggestion.get('explanation') or run['reason'] or 'the step that needed a person'
            if suggestion:
                run['handled'].add(suggestion['id'])
            run['history'].append('The person says they did this step themselves: ' + what[:300])
            run['notes'].append('The person did the step you stopped for. Look at the screen and carry on from there; do not repeat that step.')
            run.update(running=True, state='running', suggestion=None, reason=None, stop=False, blocked=False)
        self.sessions.record(sid, 'session_autorun_started', {'task': run['task'][:300], 'target': run['target'], 'run': run['id'], 'after': 'person'})
        self.chat.add(sid, 'system', 'You did this step yourself, so it is not recorded and cannot be undone here: ' + what[:3700])
        self._spawn(sid, self._run, sid, False)
        return self.status(sid)

    def manual(self, sid, computer, action, description):
        """One action a person chose (/api/live/action): recorded and checked like an agent step, never resumes an agent."""
        if computer != self._computer(sid):
            raise ValueError('Computer does not match session')
        if not isinstance(action, dict) or action.get('action') not in SAFE_ACTIONS:
            raise ValueError('Unsupported live action')
        with self._lock:
            if self._runs.get(sid, {}).get('running'):
                raise ValueError('The agent is running on this session; stop it or approve its step instead')
            target = self._target(sid, '')
            run = self._runs.setdefault(sid, {'id': secrets.token_hex(6), 'running': False, 'state': 'idle', 'steps': 0, 'done': False,
                                              'reason': None, 'suggestion': None, 'stop': False, 'task': '', 'computer': computer,
                                              'limit': self.max_steps, 'target': target, 'history': [], 'notes': [], 'effects': [],
                                              'handled': set(), 'last': [], 'irreversible_labels': {}, 'warned': False,
                                              'typed': []})
        reply = {'explanation': str(description or 'Approved by you')[:300], 'action': action, 'page_url': '', 'target': ''}
        outcome = self._dispatch(sid, run, reply, approved=True, category=None, key='manual:' + secrets.token_hex(8))
        return outcome

    def wait(self, sid, timeout=10):
        thread = self._threads.get(sid)
        if thread:
            thread.join(timeout)

    # -- internals ---------------------------------------------------------------------------
    def _spawn(self, sid, fn, *args):
        thread = threading.Thread(target=fn, args=args, daemon=True)
        self._threads[sid] = thread
        thread.start()

    @staticmethod
    def _pending(run, suggestion_id):
        suggestion = (run or {}).get('suggestion')
        if run and suggestion_id in run['handled']:
            raise ValueError('This suggestion was already handled')
        if not run or run['state'] != 'awaiting_approval' or not suggestion or suggestion['id'] != suggestion_id:
            raise ValueError('This suggestion is no longer waiting for you')
        return suggestion

    def _agent(self, sid):
        resources = self.sessions.state(sid)['document']['resources']
        return resources, ((resources.get('agent') or {}).get('state') or {})

    def _computer(self, sid):
        resources, agent = self._agent(sid)
        found = ((resources.get('computer') or {}).get('state') or {}).get('id') or agent.get('computer')
        if not found:
            raise ValueError('This session has no computer')
        return found

    def _target(self, sid, task):
        """The site this session works on: bound when the session was made, else taken from the task once and stored."""
        resources, agent = self._agent(sid)
        if isinstance(agent.get('target'), dict) and agent['target'].get('host'):
            found = target_from(task)
            if found and not same_site(agent['target']['url'], found['url']):
                raise ValueError(f"This session is bound to {agent['target']['host']}; the task names {found['host']}. Start a new session for another site.")
            return agent['target']
        found = target_from(task)
        if found and 'agent' in resources:
            resources = json.loads(json.dumps(resources))
            resources['agent']['state']['target'] = found
            self.sessions.update(sid, resources)
        return found

    def _from_history(self, sid):
        """No run in memory: what the session's events say. A run that started and never ended was cut off by a restart."""
        empty = {'running': False, 'state': 'idle', 'steps': 0, 'done': False, 'reason': None, 'suggestion': None, 'target': None}
        try:
            events = self.sessions.state(sid)['events']
        except Exception:
            return empty
        started = [e for e in events if e['kind'] == 'session_autorun_started']
        if not started:
            return empty
        ended = [e for e in events if e['kind'] == 'session_autorun_ended' and e['seq'] > started[-1]['seq']]
        detail = _detail(ended[-1] if ended else started[-1])
        if ended:
            return {**empty, 'state': detail.get('state', 'stopped'), 'steps': detail.get('steps', 0), 'done': detail.get('state') == 'completed',
                    'reason': detail.get('reason'), 'target': detail.get('target')}
        return {**empty, 'state': 'interrupted', 'target': detail.get('target'),
                'reason': 'Time Machine stopped while the agent was running; the agent is not running now. Check the history before starting again.'}

    def _set(self, sid, **fields):
        with self._lock:
            self._runs[sid].update(fields)

    def _end(self, sid, state, reason):
        with self._lock:
            run = self._runs[sid]
            run.update(running=False, state=state, done=state == 'completed', reason=reason)
            if state != 'awaiting_approval':
                run['suggestion'] = None
            steps, target = run['steps'], run['target']
        if state in END_STATES:
            try:
                self.control.flag(sid, 'pause_after_step', False)   # that button was for the agent run: it must not stop the next undo after one step
            except Exception:
                pass
            try:
                self.sessions.record(sid, 'session_autorun_ended', {'state': state, 'reason': reason, 'steps': steps, 'target': target})
            except Exception:
                pass

    def _halt(self, sid):
        """Why the run must end now, or None. A paused session waits here until it is resumed."""
        while True:
            control = self.control.get(sid)
            if control['abort']:
                self.control.flag(sid, 'abort', False)   # consumed: the next undo or run must not see it
                return 'Aborted by you'
            if control['state'] == 'stopped' or self._runs[sid]['stop']:
                return 'Stopped by you'
            if control['state'] != 'paused':
                return None
            self.sleep(self.poll)

    def _ask(self, sid, explanation, action, why, approvable=True, category='unknown'):
        """Stop and leave the step for the person. Nothing has run."""
        sug = {'id': secrets.token_hex(8), 'explanation': str(explanation or 'the next step'), 'action': action,
               'why': why, 'approvable': bool(action) and approvable, 'category': category}
        text = 'Needs your approval: ' + sug['explanation'] + ' (' + why + ')'
        self.chat.add(sid, 'system', text[:3900])
        self.sessions.record(sid, 'autorun_suggestion', {'id': sug['id'], 'explanation': sug['explanation'][:300], 'why': why,
                                                         'approvable': sug['approvable']})
        with self._lock:
            self._runs[sid]['suggestion'] = sug
        self._end(sid, 'awaiting_approval', 'Needs your approval: ' + sug['explanation'])

    def _progress(self, run):
        parts = [run['task']]
        if run['target']:
            parts.append(f"Work only on {run['target']['url']} (host {run['target']['host']}). Time Machine opened it in the browser at the start. "
                         'Report the address bar URL in page_url every time.')
        steps = run['history']
        if steps:
            shown = steps[-10:]
            lines = [f'{i}. {s}' for i, s in enumerate(shown, len(steps) - len(shown) + 1)]
            parts.append('Steps already done on this computer (' + str(len(steps)) + '):\n' + '\n'.join(lines))
        if run['notes']:
            parts.append('Notes from Time Machine:\n' + '\n'.join('- ' + n for n in run['notes'][-4:]))
        parts.append('Continue from the current screen. A step is done only after you return it as the action and the screen shows the result. '
                     'When everything is done return status "done" and action null.')
        return '\n\n'.join(parts)

    def _probe_for(self, run):
        """The probe for the site this session is bound to (Northwind or Shopify); never for any other site or account."""
        target = run.get('target')
        for source, adapter in self.adapters.items():
            if target and getattr(adapter, 'serves', None) and adapter.serves(target['url']):
                return {'source': source, 'target': {'paths': list(adapter.everything)}}
        return None

    def _watched(self, run):
        probe = self._probe_for(run)
        return self.adapters[probe['source']] if probe else None

    def _open_target(self, sid, run):
        """Load the target fresh so the agent never reasons from a page an earlier task left behind."""
        url = run['target']['url']
        try:
            self.live.action(run['computer'], {'action': 'open_url', 'text': url, 'url': url})
            how = 'open_url'
        except MaritimeError as error:
            if error.kind not in ('rejected', 'not_found') or error.status == 404:
                raise
            # a new tab first: a popup window left focused has an address bar that cannot be typed into
            for step in ({'action': 'key', 'text': 'ctrl+t'}, {'action': 'key', 'text': 'ctrl+l'}, {'action': 'type', 'text': url + '\n'}):
                self.live.action(run['computer'], step)
            how = 'address bar'
        self.sessions.record(sid, 'autorun_opened_target', {'url': url, 'how': how})
        run['history'].append(f'Time Machine opened {url}')
        self.sleep(2.0)

    def _run(self, sid, fresh):
        try:
            with self._lock:
                run = self._runs[sid]
            if fresh and hasattr(self.live, 'restart_screen'):   # earlier tasks may have used up the screen's connections: start this one clean
                self.live.restart_screen(run['computer'])
            if fresh:
                self._open_page_reader(sid, run)   # before the task's page opens: it may start the browser again
            if fresh and run['target']:
                self._open_target(sid, run)
            self._loop(sid, run)
        except Exception as error:   # never take the server thread down with it
            try:
                self._end(sid, 'failed', 'Stopped by an error: ' + (str(error) or type(error).__name__))
            except Exception:
                pass

    def _open_page_reader(self, sid, run):
        web = self.adapters.get('web')
        if not web or self._probe_for(run):   # a connected shop is read through its own API; its browser is left alone
            return
        try:
            web.ready(run['computer'])
        except Exception as error:
            run['web'] = False
            self.sessions.record(sid, 'page_reader_unavailable', {'reason': str(error)[:300]})

    def _resume(self, sid, suggestion):
        try:
            with self._lock:
                run = self._runs[sid]
            reason = self._halt(sid)
            if reason:
                return self._end(sid, 'stopped', reason)
            reply = {'explanation': suggestion['explanation'], 'action': suggestion['action'],
                     'page_url': suggestion.get('page_url', ''), 'target': suggestion.get('label', '')}
            if not self._step(sid, run, reply, approved=True, category=suggestion['category'], key='approved:' + suggestion['id']):
                return
            self._loop(sid, run)
        except Exception as error:
            try:
                self._end(sid, 'failed', 'Stopped by an error: ' + (str(error) or type(error).__name__))
            except Exception:
                pass

    def _loop(self, sid, run):
        unusable, nudged, rejected = 0, 0, 0
        while True:
            reason = self._halt(sid)
            if reason:
                return self._end(sid, 'stopped', reason)
            if run['steps'] >= run['limit']:
                return self._end(sid, 'incomplete', f"Reached the limit of {run['limit']} steps before the agent said it was finished")
            try:
                reply = self.live.suggest(run['computer'], self._progress(run))
                if not isinstance(reply, dict):
                    raise ValueError('The model did not return a usable action')
                given = reply.get('action')
                if given and not (isinstance(given, dict) and isinstance(given.get('action'), str) and given['action'].strip()):
                    raise ValueError('The model did not return a usable action')   # garbled: nothing a person could approve
            except ValueError as error:
                if 'usable action' not in str(error):
                    raise
                unusable += 1
                if unusable > 2:
                    return self._end(sid, 'failed', 'Stopped by an error: ' + str(error))
                self.chat.add(sid, 'system', 'The model gave an unusable reply, retrying')
                continue
            unusable = 0
            explanation, action = str(reply.get('explanation') or '').strip(), reply.get('action')
            status = str(reply.get('status') or '').strip().lower()
            if not action:
                claimed = status in DONE_WORDS or (not status and bool(DONE_TEXT.search(explanation)))
                finished = claimed and not PENDING.search(explanation)
                if status == 'blocked':
                    run['blocked'] = True
                    if explanation:
                        self.chat.add(sid, 'agent', explanation[:3900])
                    return self._end(sid, 'incomplete', 'The agent says it cannot continue: ' + (explanation[:300] or 'no reason given'))
                if finished:
                    return self._finish(sid, run, explanation)
                if nudged < 1:   # one reminder: a described step is not a done step
                    nudged += 1
                    run['notes'].append('Your last reply returned no action but did not finish the task'
                                        + (f' ("{explanation[:160]}")' if explanation else '')
                                        + '. If a step remains, return it as the action. If it is truly finished, return status "done".')
                    continue
                if explanation:
                    self.chat.add(sid, 'agent', explanation[:3900])
                return self._end(sid, 'incomplete', 'The agent stopped without finishing: ' + (explanation[:300] or 'no reason given'))
            nudged = 0
            if not isinstance(action, dict) or action.get('action') not in SAFE_ACTIONS:
                return self._ask(sid, explanation or 'an action that needs your decision', action, 'this kind of action is not run automatically')
            outcome = self._step(sid, run, reply)
            if outcome is False:
                return
            if outcome == 'rejected':
                rejected += 1
                if rejected > 2:
                    return self._end(sid, 'failed', 'The computer rejected three actions in a row: ' + run['notes'][-1][:300])
                continue
            rejected = 0
            if self._looping(run):
                return self._end(sid, 'incomplete', 'The agent repeated the same step three times without any observed change')
            self.sleep(self.step_delay)

    def _looping(self, run):
        last = run['last'][-3:]
        return len(last) == 3 and len({a for a, _ in last}) == 1 and not any(changed for _, changed in last)

    def _finish(self, sid, run, explanation):
        """The model says it is finished: say so, and next to it what Time Machine actually saw happen."""
        if explanation:
            self.chat.add(sid, 'agent', explanation[:3900])
        summary = self._observed_summary(sid, run)
        self.chat.add(sid, 'system', summary[:3900])
        answer = (' Its answer: ' + explanation[:400]) if explanation else ''
        self._end(sid, 'completed', 'The agent reports the task finished.' + answer + ' ' + summary[:600])

    def _observed_summary(self, sid, run):
        ids = set(run['effects'])
        effects = [e for e in self.sessions.effects(sid) if e['id'] in ids]
        changes, kept, unseen = [], [], 0
        for e in effects:
            changed, before, after = e.get('changed') or {}, e.get('before') or {}, e.get('after') or {}
            if e['operation_key'].endswith(':appended'):
                kept.append(e['detail'].split('): ', 1)[-1])
                continue
            for k in sorted(changed):
                if '#Page ' in k:   # moving between pages changes nothing
                    continue
                if e.get('source') in probes.PAGE_SOURCES:
                    if changed[k] == 'state':
                        changes.append(f'{k.split("#", 1)[-1]}: {before.get(k) or "not there"} → {after.get(k) or "gone"}')
                elif changed[k] == 'state':
                    changes.append(f'{k.split(":")[-2] if k.endswith(":qty") else k.split(":")[-1]} {before.get(k)} → {after.get(k)}')
                elif changed[k] == 'append_only':
                    kept.append(str(after.get(k)))
            if e.get('category') == 'unknown' and not e.get('probe'):
                unseen += 1
        parts = ['What Time Machine observed: ' + ('; '.join(changes) if changes else 'no recorded state changes') + '.']
        if kept:
            parts.append('Side effects that cannot be undone: ' + '; '.join(kept) + '.')
        if unseen:
            parts.append(f'{unseen} step(s) changed nothing Time Machine could see on the page.' if self._reads_pages(run)
                         else f'{unseen} step(s) on a site Time Machine cannot read; their outcome was not observed.')
        if self._reads_pages(run):
            parts.append('Read from the page itself; what a site does elsewhere is not checked.')
        elif not self._probe_for(run):
            parts.append('No probe watches this site, so effects outside the computer are not checked.')
        return ' '.join(parts)

    def _reads_pages(self, run):
        return bool(self.adapters.get('web')) and run.get('web') is not False and not self._probe_for(run)

    # -- one step ------------------------------------------------------------------------------------
    def _step(self, sid, run, reply, approved=False, category=None, key=None):
        """Check, record, run and settle one step. False ends the run (already ended); 'rejected' asks the model again."""
        explanation = str(reply.get('explanation') or '').strip()
        action = cap_scroll(reply['action'])
        reply = {**reply, 'action': action}
        label = str(reply.get('target') or '').strip()[:120]
        page = str(reply.get('page_url') or '').strip()[:500]
        typed = action.get('text') if action['action'] in ('type', 'triple_click') else None
        if not approved:
            if looks_secret(typed) or fills_secret(action, explanation, label):
                secret = str(action.get('text') or '')   # never shown, logged or kept: the person types it on the computer
                shown = explanation.replace(secret, '••••') if len(secret) > 2 else explanation
                self._ask(sid, shown or 'a step that types sensitive details', {**action, 'text': '••••'},
                          'it enters a password, card or security code; please type it yourself', approvable=False)
                return False
            # Only a step that can submit something (click, Enter, typed newline, opening a URL) is judged, by what it acts on:
            # "scroll down to find the Place order button" and typing "buy milk" commit nothing; the click or Enter is judged.
            if risky_step(action, explanation, label, run['typed']):
                words = ' '.join(x for x in (_intent(explanation, run['typed']), label) if x)
                self._ask(sid, explanation or 'a step that may change something that cannot be undone', action,
                          'it may pay, order, send, delete or sign in', category=risk_category(words))
                self._remember(run, reply)
                return False
            off = self._off_target(run, action, page)
            if off:
                return self._recover_target(sid, run, off)
            repeat = run['irreversible_labels'].get(self._label_key(explanation, label))
            if repeat and may_change(action):
                self._ask(sid, explanation, action, f'the same step earlier caused something that cannot be undone ({repeat[:120]})',
                          category='update' if self._probe_for(run) else 'send')   # with a probe, what it changes is observed, not assumed
                self._remember(run, reply)
                return False
        reason = self._halt(sid)   # the person may have stopped it while the model was thinking
        if reason:
            self._end(sid, 'stopped', reason)
            return False
        outcome = self._dispatch(sid, run, reply, approved, category, key)
        if outcome in ('failed', 'refused'):
            return False
        if outcome == 'rejected':
            return 'rejected'
        if typed:
            run['typed'].append(str(typed))
        run['history'].append((explanation or action['action']) + ' [' + action['action'] + ']' + (' (approved by the person)' if approved else ''))
        self._set(sid, steps=run['steps'] + 1)
        if explanation:
            self.chat.add(sid, 'agent', explanation[:3900])
        return True

    def _remember(self, run, reply):
        with self._lock:
            sug = run['suggestion']
            if sug:
                sug['page_url'], sug['label'] = str(reply.get('page_url') or ''), str(reply.get('target') or '')

    @staticmethod
    def _label_key(explanation, label):
        return (label or re.sub(r'\W+', ' ', explanation).strip()).lower()[:120]

    def _off_target(self, run, action, page):
        """Why this step would act outside the session's target, or None."""
        target = run['target']
        if not target:
            return None
        if action['action'] in ('open_url', 'type', 'triple_click'):
            dest = (URLISH.search(str(action.get('text') or action.get('url') or '')) or [''])[0]
            if host_of(dest) and not same_site(target['url'], dest):
                return f'it would open {host_of(dest)}, not {target["host"]}'
        seen = host_of(page)
        if seen and not same_site(target['url'], page) and may_change(action):
            return f'the browser is on {seen}, not {target["host"]}'
        return None

    def _recover_target(self, sid, run, why):
        """Return the browser to the target once per run; a second time, stop rather than act somewhere unrecorded."""
        with self._lock:
            run['returned'] = run.get('returned', 0) + 1
            again = run['returned'] > 1
        if again or not run['target']:
            self._end(sid, 'stopped', 'Stopped before acting on the wrong site: ' + why)
            return False
        self.chat.add(sid, 'system', 'Time Machine did not run that step because ' + why + '; it opened the task site again.')
        run['notes'].append('Your last step was not run because ' + why + '. Time Machine reopened ' + run['target']['url'] + '.')
        self._open_target(sid, run)
        return 'rejected'

    def _gate_action(self, run, reply, category, key):
        action = reply['action']
        page = str(reply.get('page_url') or '')
        server = (run['target'] or {}).get('host') or 'maritime-computer'
        # 'turn' moves on whenever a different step ran in between, so Enter after each new to-do is not "the same action again"
        turn = run.get('turn', 0) + (json.dumps(action, sort_keys=True) != run.get('signature'))
        args = {**action, 'page': host_of(page), 'target': str(reply.get('target') or '')[:120], 'turn': f"{run['id']}:{turn}"}
        return {'channel': 'autorun', 'server': server, 'description': (str(reply.get('explanation') or '').strip() or 'Agent ran ' + action['action'])[:300], 'tool': 'computer.' + action['action'], 'args': args,
                'args_redacted': redact(args), 'args_hash': args_hash(server, 'computer.' + action['action'], args),
                'category': category, 'op_key': f"autorun:{run['id']}:{key}", 'resources': []}

    def _dispatch(self, sid, run, reply, approved, category, key):
        """Record before dispatch, run on the computer, settle. Returns 'ok', 'rejected', 'failed' or 'refused'."""
        action = reply['action']
        explanation = str(reply.get('explanation') or '').strip()
        detail = (explanation or 'Agent ran ' + action['action'])[:300]
        probe = self._probe_for(run)
        changing = may_change(action)
        probe = probe if changing else None   # a scroll, plain typing or a shortcut key cannot change the store: no need to read it twice
        if approved and probe and category in ('financial', 'send', 'delete') and not risky_label(reply.get('target')):
            category = 'unknown'   # the words in the explanation tripped the stop; the clicked label is harmless, so the store's own change decides
        key = key or f"step:{run['steps'] + 1}:{secrets.token_hex(3)}"
        if category is None or category == 'unknown':
            category = ('update' if probe else 'unknown') if changing else 'read'
        gate_action = self._gate_action(run, reply, category, key)
        if category == 'read':   # cannot change anything outside the computer: recorded, never gated or held
            meta = {k: gate_action[k] for k in ('category', 'channel', 'server', 'tool', 'args_redacted', 'args_hash')}
            try:
                eid = self.recorder.begin(sid, gate_action['op_key'], 'external', detail, probe, meta=meta)
            except Exception as error:   # the probe could not read: record it without one, and say so
                eid = self.sessions.effect(sid, gate_action['op_key'], 'external', 'pending', detail, meta=meta)
                self._unverified_note(sid, run, str(error) or type(error).__name__)
        else:
            try:
                # no waiting row in the ledger: the agent asks with its own card, and the step is recorded once, when it runs
                decision = self.gate.begin(sid, gate_action, probe, approved=approved, record_wait=False)
            except Exception as error:
                decision = {'decision': 'refuse', 'reason': str(error)}
            if decision['decision'] == 'require_approval':
                self._ask(sid, explanation, action, decision.get('reason') or 'policy requires approval', category=category)
                self._remember(run, reply)
                return 'refused'
            if decision['decision'] == 'refuse':
                if decision.get('reason') == 'Session is paused':
                    return 'rejected' if self._halt(sid) is None else self._stopped(sid)
                why = str(decision.get('reason'))
                if probe and why.startswith('Time Machine unavailable'):   # fail closed: an unrecordable step is never run
                    why = self._watched(run).label + ' could not be read to record the step first, so it was not run (' + why.split(': ', 1)[-1] + ')'
                self._end(sid, 'failed', 'Time Machine refused the step: ' + why)
                return 'failed'
            eid = decision['effect']
            if decision['decision'] == 'stage':   # a send waits out its hold, and can still be cancelled
                self.chat.add(sid, 'system', f"Holding '{detail}' for {round(decision['until'] - time.time())} s before it runs; cancel it in the history to stop it.")
                if not self.gate.wait_for_release(sid, eid, decision['until']):
                    self._end(sid, 'stopped', 'The held step was cancelled before it ran')
                    return 'failed'
        signature = json.dumps(action, sort_keys=True)
        if signature != run.get('signature'):
            run['turn'], run['signature'] = run.get('turn', 0) + 1, signature
        run['effects'].append(eid)
        web = self.adapters.get('web') if run.get('web') is not False and not probe else None
        typing = bool(web) and (action['action'] in ('type', 'key') and not changing or action['action'] == 'triple_click' and bool(action.get('text')))
        watch = None if probe or typing or not changing or category in ('send', 'financial') else self._screen_before(sid, run, action)
        if typing:
            self._before_typing(sid, run, web)
        elif category in ('send', 'financial'):
            run.pop('before_typing', None)   # what a sent message adds to the page is never a later step's change
        try:
            self.live.action(run['computer'], action)
        except Exception as error:
            return self._action_failed(sid, run, eid, action, error)
        self._settle(sid, run, eid, action, probe, changing, explanation, reply, watched=bool(watch))
        if watch:
            if watch[0] is self.adapters.get('web'):
                self._web_after(sid, run, eid, watch, risky=reply.get('target') if approved and risky_step(action, explanation, reply.get('target'), run.get('typed') or ()) else None)
            else:
                self._screen_after(sid, run, eid, watch)
        elif typing and run.get('before_typing'):
            self._web_after(sid, run, eid, (web, run['before_typing']), typed=True)
        return 'ok'

    def _stopped(self, sid):
        self._end(sid, 'stopped', self._halt(sid) or 'Stopped by you')
        return 'failed'

    def _action_failed(self, sid, run, eid, action, error):
        rejected = isinstance(error, MaritimeError) and error.kind in ('rejected', 'not_found', 'auth', 'limit')
        try:
            if rejected:
                self.sessions.reconcile(sid, eid, 'not_completed', 'Maritime refused the action before it ran: ' + str(error))
            elif self.sessions.get_effect(sid, eid)['status'] == 'pending':
                self.sessions.mark_unknown(sid, eid, 'The computer did not confirm the action; it may have run: ' + str(error))
        except Exception:
            pass
        if rejected and error.kind == 'rejected':   # usually an invalid action from the model: tell it and carry on
            run['notes'].append(f"The computer rejected your last {action['action']} action: {error.message or error}. Return a valid action.")
            self.chat.add(sid, 'system', 'The computer rejected that action: ' + str(error)[:300])
            return 'rejected'
        self._end(sid, 'failed', 'Stopped by an error: ' + (str(error) or type(error).__name__))
        return 'failed'

    def _screen_before(self, sid, run, action):
        """Part 3, off unless switched on: what the page showed before a changing step on a site nothing else watches."""
        web, screen = self.adapters.get('web'), self.adapters.get('screen')
        if web and run.get('web') is not False:
            try:
                now, typed = web.before(run['computer'], action), run.pop('before_typing', None)
                if typed and typed['doc'] == now['doc']:   # what was typed since belongs to the step that saves it
                    now = {**typed, 'clicked': now.get('clicked'), 'restless': now.get('restless')}
                return web, now
            except Exception as error:
                self.sessions.record(sid, 'page_unread', {'reason': str(error)[:300]})
        if not screen or action['action'] == 'open_url':
            return None
        try:
            return (screen, *screen.snapshot({'computer': run['computer']}))
        except Exception as error:
            self._screen_note(sid, run, error)
            return None

    def _before_typing(self, sid, run, web):
        """Typing usually saves nothing by itself; the step that does needs to know what the page held before it."""
        try:
            now = web.before(run['computer'])
        except Exception as error:
            return self.sessions.record(sid, 'page_unread', {'reason': str(error)[:300]})
        if (run.get('before_typing') or {}).get('doc') != now['doc']:
            run['before_typing'] = now

    def _web_after(self, sid, run, eid, watch, typed=False, risky=None):
        """Record what the page's own contents say this step did: changed something, only moved to another page, or sent something off."""
        web, before = watch
        try:
            self.sleep(0.5)
            found = web.after(run['computer'], before)
            if not found and not typed:   # some sites answer a click late
                self.sleep(1.5)
                found = web.after(run['computer'], before)
        except Exception as error:
            return self._screen_note(sid, run, error)
        if not found or typed and not found.get('stored'):   # typed but not saved yet: the next step answers for it
            return
        if typed:
            run.pop('before_typing', None)
            self.sessions.annotate(sid, eid, category='update')   # this site saves while you type
        if risky is not None and found['kind'] == 'page':   # a person had to approve it, so more may have happened than opening a page
            found = {'kind': 'sent', 'to': host_of(found['target']['to']), 'label': str(risky or 'that button'), 'posted': False}
        if found['kind'] == 'sent':
            what = (f"it sent a form to {found['to']} ({found['label'][:80]})" if found.get('posted') else
                    f'"{found["label"][:80]}" on {found["to"]} may have sent, booked or ordered something')
            self.sessions.annotate(sid, eid, category='send')
            self.sessions.record(sid, 'irreversible_side_effect', {'id': eid, 'effects': [what]})
            self.chat.add(sid, 'system', ('This step cannot be undone: ' + what)[:3900])
            return
        if found['kind'] == 'unsure':
            self.sessions.annotate(sid, eid, category='composite')
            self.sessions.record(sid, 'irreversible_side_effect', {'id': eid, 'effects': [found['why']]})
            self.chat.add(sid, 'system', ('This step cannot be undone: ' + found['why'])[:3900])
            return
        self.sessions.annotate(sid, eid, probe={'source': 'web', 'target': found['target']}, source='web', before=found['before'],
                               inverse='restore_conditional')
        self.sessions.observe(sid, eid, found['after'], found['changed'])
        if run['last']:
            run['last'][-1] = (run['last'][-1][0], True)

    def _screen_after(self, sid, run, eid, watch):
        screen, url, before = watch
        try:
            self.sleep(1.5)
            now, after = screen.snapshot({'computer': run['computer']}, names=list(before))
        except Exception as error:
            return self._screen_note(sid, run, error)
        partial = not (before.whole and after.whole)
        if partial:   # on a page that scrolls, things come into and go out of view: only compare what was seen both times
            both = set(before) & set(after)
            before, after = {k: before[k] for k in both}, {k: after[k] for k in both}
        changed = probes.changed_keys(before, after)
        if now != url or not changed:   # another page is navigation, not a change that can be put back
            return
        target = {'computer': run['computer'], 'url': 'https://' + url, 'names': sorted(set(before) | set(after)), 'partial': partial}
        self.sessions.annotate(sid, eid, probe={'source': 'screen', 'target': target}, source='screen', before=before,
                               inverse='restore_conditional')
        self.sessions.observe(sid, eid, after, {k: 'state' for k in changed})

    def _screen_note(self, sid, run, error):
        if not run.get('screen_warned'):
            run['screen_warned'] = True
            self.chat.add(sid, 'system', ('A step could not be read from the page, so it cannot be undone: ' + str(error))[:3900])

    def _unverified_note(self, sid, run, reason):
        with self._lock:
            warned, run['warned'] = run['warned'], True
        if not warned:
            self.chat.add(sid, 'system', self._watched(run).label + ' could not be read, so steps are recorded as unverified and cannot be undone automatically: ' + reason[:300])

    def _settle(self, sid, run, eid, action, probe, changing, explanation, reply, watched=False):
        effect = self.sessions.get_effect(sid, eid)
        signature = json.dumps(action, sort_keys=True)
        if effect['status'] != 'pending':
            run['last'].append((signature, True))
            return
        where = (run['target'] or {}).get('host') or 'this site'
        if not effect.get('probe'):
            if probe:   # the store was meant to be read but could not be
                self._mark_unknown(sid, eid, 'The store could not be read before this step, so its outcome was not observed')
            elif watched:
                self.sessions.complete(sid, eid, f'The computer accepted the {action["action"]}. {where} was read before and after it')
            elif changing:
                self.sessions.complete(sid, eid, f'The computer accepted the {action["action"]}. No probe watches {where}: '
                                                 'whether it changed anything outside the computer was not observed')
            else:
                self.sessions.complete(sid, eid, f'The computer accepted the {action["action"]}; a {action["action"]} cannot change anything outside the computer')
            run['last'].append((signature, False))
            return
        try:
            saving = changing and (re.search(r'\bsave\b', str(reply.get('target') or ''), re.I) or re.search(r'\bclick(?:ing)? (?:on )?(?:the )?save\b', explanation, re.I))
            settled = self.recorder.settle(sid, eid, attempts=10 if saving else 1, wait=1.0)   # a real save can take several seconds to show
        except Exception as error:
            self._mark_unknown(sid, eid, 'The store could not be read after this step: ' + (str(error) or type(error).__name__))
            self._unverified_note(sid, run, str(error) or type(error).__name__)
            run['last'].append((signature, True))
            return
        if settled['status'] == 'unknown':
            site = self._watched(run)
            why = (f'No change in {site.label} ({", ".join(site.everything)}) after this {action["action"]}, on the store the session is bound to ({where})'
                   + ('' if host_of(reply.get('page_url')) else '; the agent did not report the page address'))
            self.recorder.reconcile(sid, eid, 'completed', why)
            run['last'].append((signature, False))
            return
        run['last'].append((signature, True))
        appended = [e for e in self.sessions.effects(sid) if e['operation_key'] == settled['operation_key'] + ':appended']
        own = [str((settled.get('after') or {}).get(k)) for k, role in (settled.get('changed') or {}).items() if role == 'append_only']
        kept = [a['detail'].split('): ', 1)[-1] for a in appended] + own
        if appended:
            run['effects'] += [a['id'] for a in appended]
        if kept:
            run['irreversible_labels'][self._label_key(explanation, str(reply.get('target') or ''))] = '; '.join(kept)
            note = 'This step also caused something Time Machine cannot undo: ' + '; '.join(kept)
            self.chat.add(sid, 'system', note[:3900])
            self.sessions.record(sid, 'irreversible_side_effect', {'id': eid, 'effects': kept[:5]})
            run['notes'].append(note[:300])

    def _mark_unknown(self, sid, eid, reason):
        try:
            self.sessions.mark_unknown(sid, eid, reason)
        except Exception:
            pass


def _detail(event):
    try:
        value = json.loads(event['detail'])
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}
