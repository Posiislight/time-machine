"""Runs a live Maritime task step by step on its own. Dashboard/recovery plane: execution-plane modules must not import it.

Each step asks the model for ONE action, records it as a pending effect (the same path as /api/live/action),
runs it on the computer and settles the effect. Anything that could be irreversible, or that touches passwords,
cards or payments, is never run: the agent stops and leaves the suggestion in the chat for the person to approve.
"""
import re
import secrets
import threading
import time

import classifier
from live import Live
from recorder import Recorder

SAFE_ACTIONS = ('left_click', 'type', 'key', 'scroll', 'open_url', 'ui_tree')
OPPOSITE = {'up': 'down', 'down': 'up', 'left': 'right', 'right': 'left'}
RISKY_RANK = classifier.RANK['delete']

SECRET_TEXT = re.compile(r'passw|passcode|\bcvv\b|\bcvc\b|\bpin\b|(?:\d[ -]?){13,19}', re.I)
SECRET_TASK = re.compile(r'\b(?:enter|type|fill(?: in)?|input|use)\b[^.]{0,40}\b(?:password|passcode|card|cvv|cvc|payment|iban)', re.I)
RISKY_EXPLANATION = re.compile(
    r'\b(?:purchase[sd]?|buy(?:ing)?|checkout|check out|pay(?:ing|ment)?|place (?:the |an? |your )?order|order now|add to cart|'
    r'send(?:ing)?|submit(?:ting)?|delete[sd]?|remove[sd]?|confirm(?:ing)? (?:the )?(?:order|booking|purchase)|book(?:ing)?|'
    r'subscribe|sign ?up|log ?in|sign ?in|password|credit card|card number|card|cvv)\b', re.I)
CART_PROBE = {'source': 'store', 'target': {'paths': ['cart']}}
# Store buttons that only edit the cart, which the store probe can restore. Matched on the exact UI label.
CART_EDIT = re.compile(r'\b(?:update quantity|set shipping|set address|apply coupon)\b', re.I)
SUBMIT = re.compile(r'\bsubmit(?:ting)?\b', re.I)
BENIGN = re.compile(r'\bsubmit(?:ting)? (?:the |this |that )?(?:url|address|search|query|link)\b|\b(?:address|search) (?:bar|box)\b', re.I)


def looks_secret(text):
    return bool(isinstance(text, str) and SECRET_TEXT.search(text))


def looks_risky(explanation):
    text = BENIGN.sub(' ', str(explanation or ''))
    if CART_EDIT.search(text):   # 'Submit' next to one of these labels is the cart edit; checkout, pay, purchase and card still stop
        text = SUBMIT.sub(' ', CART_EDIT.sub(' ', text))
    if RISKY_EXPLANATION.search(text):
        return True
    return any(classifier.RANK[cat] >= RISKY_RANK and rx.search(text) for rx, cat in classifier.NAME_HINTS)


class AutoRun:
    def __init__(self, sessions, control, chat, live=None, max_steps=12, step_delay=1.0, sleep=time.sleep, poll=0.5, adapters=None):
        self.sessions, self.control, self.chat = sessions, control, chat
        self._live, self.max_steps, self.step_delay, self.sleep, self.poll = live, max_steps, step_delay, sleep, poll
        self._runs, self._threads, self._lock = {}, {}, threading.Lock()
        self.adapters = adapters or {}
        self.recorder = Recorder(sessions, self.adapters, sleep=lambda s: self.sleep(s))

    @property
    def live(self):
        return self._live or Live()

    # -- public ------------------------------------------------------------------------------
    def start(self, sid, task, max_steps=None):
        if not isinstance(task, str) or not task.strip():
            raise ValueError('Describe the task first')
        computer = self._computer(sid)
        limit = self.max_steps if max_steps is None else max(1, min(int(max_steps), 50))
        with self._lock:
            if self._runs.get(sid, {}).get('running'):
                raise ValueError('The agent is already running on this session')
            self._runs[sid] = {'running': True, 'steps': 0, 'done': False, 'reason': None, 'suggestion': None, 'needs_human': False, 'stop': False}
            thread = threading.Thread(target=self._run, args=(sid, task.strip(), computer, limit), daemon=True)
            self._threads[sid] = thread
        thread.start()
        return self.status(sid)

    def stop(self, sid):
        with self._lock:
            if sid in self._runs:
                self._runs[sid]['stop'] = True
        return self.status(sid)

    def status(self, sid):
        with self._lock:
            run = self._runs.get(sid)
            if not run:
                return {'running': False, 'steps': 0, 'done': False, 'reason': None, 'suggestion': None, 'needs_human': False}
            return {k: run[k] for k in ('running', 'steps', 'done', 'reason', 'suggestion', 'needs_human')}

    def wait(self, sid, timeout=10):
        thread = self._threads.get(sid)
        if thread:
            thread.join(timeout)

    # -- internals ---------------------------------------------------------------------------
    def _computer(self, sid):
        resources = self.sessions.state(sid)['document']['resources']
        found = ((resources.get('computer') or {}).get('state') or {}).get('id') \
            or ((resources.get('agent') or {}).get('state') or {}).get('computer')
        if not found:
            raise ValueError('This session has no computer')
        return found

    def _set(self, sid, **fields):
        with self._lock:
            self._runs[sid].update(fields)

    def _end(self, sid, reason, done=False, suggestion=None, needs_human=False):
        self._set(sid, running=False, done=done, reason=reason, suggestion=suggestion, needs_human=needs_human)

    def _halt(self, sid):
        """Why the run must end now, or None. A paused session waits here until it is resumed."""
        while True:
            control = self.control.get(sid)
            if control['abort']:
                return 'Aborted by you'
            if control['state'] == 'stopped' or self._runs[sid]['stop']:
                return 'Stopped by you'
            if control['state'] != 'paused':
                return None
            self.sleep(self.poll)

    def _ask(self, sid, explanation, action, prefix='Needs your approval: '):
        text = prefix + str(explanation or 'the next step')
        self.chat.add(sid, 'system', text[:3900])
        self._end(sid, text, suggestion={'explanation': explanation, 'action': action} if action else None, needs_human=True)

    def _progress(self, task, steps):
        if not steps:
            return task
        shown = steps[-8:]
        lines = [f'{i}. {s}' for i, s in enumerate(shown, len(steps) - len(shown) + 1)]
        return (task + '\n\nSteps already done on this computer (' + str(len(steps)) + '):\n' + '\n'.join(lines)
                + '\nContinue from the current screen. If the task is finished, return action null and put the answer in the explanation.')

    def _run(self, sid, task, computer, limit):
        try:
            if SECRET_TASK.search(task):
                return self._ask(sid, 'This task involves entering a password, card or payment details. Please do that step yourself', None)
            steps, unusable = [], 0
            while True:
                reason = self._halt(sid)
                if reason:
                    return self._end(sid, reason)
                if len(steps) >= limit:
                    return self._end(sid, f'Reached the limit of {limit} steps')
                try:
                    suggestion = self.live.suggest(computer, self._progress(task, steps))
                    if not isinstance(suggestion, dict):
                        raise ValueError('The model did not return a usable action')
                except ValueError as error:
                    if 'usable action' not in str(error):
                        raise
                    unusable += 1
                    if unusable > 2:
                        return self._end(sid, 'Stopped by an error: ' + str(error))
                    self.chat.add(sid, 'system', 'The model gave an unusable reply, retrying')
                    continue
                unusable = 0
                explanation, action = str(suggestion.get('explanation') or '').strip(), suggestion.get('action')
                if not action:
                    if suggestion.get('needs_human'):
                        return self._ask(sid, explanation or 'a step only you can do', None, 'Needs your input: ')
                    if explanation:
                        self.chat.add(sid, 'agent', explanation[:3900])
                    return self._end(sid, 'Task finished', done=True)
                if not isinstance(action, dict) or action.get('action') not in SAFE_ACTIONS:
                    return self._ask(sid, explanation or 'an action that needs your decision', action)
                typed = action.get('text') if action['action'] == 'type' else None
                if looks_risky(explanation) or looks_secret(typed) or looks_risky(typed):
                    return self._ask(sid, explanation or 'a step that may enter sensitive details or change something', action)
                reason = self._halt(sid)   # the person may have stopped it while the model was thinking
                if reason:
                    return self._end(sid, reason)
                if not self._execute(sid, computer, explanation, action):
                    return
                steps.append((explanation or action['action']) + ' [' + action['action'] + ']')
                self._set(sid, steps=len(steps))
                if explanation:
                    self.chat.add(sid, 'agent', explanation[:3900])
                self.sleep(self.step_delay)
        except Exception as error:   # never take the server thread down with it
            try:
                self._end(sid, 'Stopped by an error: ' + (str(error) or type(error).__name__))
            except Exception:
                pass

    @staticmethod
    def _may_change_cart(action):
        """Only clicks, Enter/Return and typed newlines can submit a store form; reads are checked once."""
        kind = action['action']
        if kind == 'left_click':
            return True
        if kind == 'key':
            return bool(re.search(r'return|enter', str(action.get('text') or ''), re.I))
        return kind == 'type' and '\n' in str(action.get('text') or '')

    def _execute(self, sid, computer, explanation, action):
        detail = (explanation or 'Agent ran ' + action['action'])[:300]
        if 'store' in self.adapters:
            return self._execute_probed(sid, computer, detail, action)
        undo = None
        if action['action'] == 'scroll' and action.get('scroll_direction') in OPPOSITE:
            undo = [{**action, 'scroll_direction': OPPOSITE[action['scroll_direction']]}]
        eid = self.sessions.effect(sid, secrets.token_hex(16), 'external', 'pending', detail,
                                   {'computer': computer, 'actions': undo} if undo else None,
                                   inverse='recipe' if undo else None)
        try:
            self.live.action(computer, action)
        except Exception as error:
            try:
                self.sessions.reconcile(sid, eid, 'not_completed', 'The computer rejected the action: ' + str(error))
            except Exception:
                pass
            self._end(sid, 'Stopped by an error: ' + (str(error) or type(error).__name__))
            return False
        self.sessions.reconcile(sid, eid, 'completed', 'The computer accepted the ' + action['action'] + ' action')
        return True

    def _unverified(self, sid, eid, reason):
        try:
            self.sessions.mark_unknown(sid, eid, reason)
        except Exception:
            pass
        with self._lock:
            warned = self._runs[sid].get('warned')
            self._runs[sid]['warned'] = True
        if not warned:
            self.chat.add(sid, 'system', 'Northwind Supply could not be read, so this step is recorded as unverified and cannot be undone automatically: ' + reason[:300])

    def _execute_probed(self, sid, computer, detail, action):
        """Record the action with the store probe: read the cart, run the step, settle to read it again."""
        key = secrets.token_hex(16)
        try:
            eid = self.recorder.begin(sid, key, 'external', detail, CART_PROBE)
            probed = True
        except Exception as error:   # the store cannot be read: still run the step, but never silently untracked
            eid, probed, why = self.sessions.effect(sid, key, 'external', 'pending', detail), False, str(error) or type(error).__name__
        try:
            self.live.action(computer, action)
        except Exception as error:
            try:
                self.sessions.reconcile(sid, eid, 'not_completed', 'The computer rejected the action: ' + str(error))
            except Exception:
                pass
            self._end(sid, 'Stopped by an error: ' + (str(error) or type(error).__name__))
            return False
        if not probed:
            self._unverified(sid, eid, why)
            return True
        try:
            effect = self.recorder.settle(sid, eid, attempts=3 if self._may_change_cart(action) else 1, wait=1.0)
            if effect['status'] == 'unknown':   # the cart did not change: a read-only step, not an unresolved one
                self.recorder.reconcile(sid, eid, 'completed', 'Northwind Supply: the cart did not change')
        except Exception as error:
            self._unverified(sid, eid, str(error) or type(error).__name__)
        return True
