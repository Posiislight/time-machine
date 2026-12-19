import threading
import unittest
from unittest.mock import patch
from live import MaritimeError, Live

class LiveTests(unittest.TestCase):
    def test_create_uses_documented_route_and_stable_user(self):
        with patch.object(Live,'request',return_value={'id':'computer-1'}) as request:
            self.assertEqual(Live().create('local-user','android')['id'],'computer-1')
            self.assertEqual(request.call_args.args,('/api/v1/computers',{'externalUserId':'local-user','name':'Time Machine / local-user','os':'android'}))
    def test_actions_reject_unsafe_transport_paths_and_unknown_tools(self):
        with self.assertRaises(ValueError):Live().action('../outside',{'action':'key'})
        with self.assertRaises(ValueError):Live().action('valid',{'action':'exec'})
    def test_missing_key_returns_clear_error(self):
        with patch.dict('os.environ',{'MARITIME_API_KEY':''}):
            with self.assertRaisesRegex(ValueError,'Settings'):Live().capture('valid')


class SuggestParsingTests(unittest.TestCase):
    def ask(self, *contents):
        import io, json
        calls = []

        def fake(req, timeout=0):
            content = contents[min(len(calls), len(contents) - 1)]
            calls.append(req)
            return io.BytesIO(json.dumps({'choices': [{'message': {'content': content}}]}).encode())
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'k'}), \
                patch.object(Live, 'capture', return_value={'mime': 'image/jpeg', 'image': 'AAA'}), \
                patch('live.urllib.request.urlopen', side_effect=fake):
            try:
                return Live().suggest('c', 'task'), calls
            except ValueError as error:
                error.calls = calls
                raise

    def test_plain_fenced_and_prose_wrapped_json(self):
        good = '{"explanation":"x","action":{"action":"key","text":"Home"}}'
        for content in (good, '```json\n' + good + '\n```', 'Sure! Here you go: ' + good + ' Hope that helps.'):
            result, calls = self.ask(content)
            self.assertEqual(result['action']['text'], 'Home')
            self.assertEqual(len(calls), 1)

    def test_none_content_retries_once_then_succeeds(self):
        result, calls = self.ask(None, '{"explanation":"ok","action":null}')
        self.assertIsNone(result['action'])
        self.assertEqual(len(calls), 2)

    def test_unusable_three_times_raises_clear_value_error(self):   # a reply cut off while the model is still thinking is asked for again, twice
        for bad in (None, '', 'no json here'):
            with self.assertRaisesRegex(ValueError, 'did not return a usable action') as ctx:
                self.ask(bad)
            self.assertEqual(len(ctx.exception.calls), 3)

    def test_bad_action_type_is_rejected_clearly(self):
        with self.assertRaisesRegex(ValueError, 'usable action'):
            self.ask('{"explanation":"x","action":"click"}')

    def test_prompt_guidance(self):
        import io, json
        seen = []
        def fake(req, timeout=0):
            seen.append(json.loads(req.data))
            return io.BytesIO(b'{"choices":[{"message":{"content":"{\\"action\\":null}"}}]}')
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'k'}), \
                patch.object(Live, 'capture', return_value={'mime': 'image/jpeg', 'image': 'AAA'}), \
                patch('live.urllib.request.urlopen', side_effect=fake):
            Live().suggest('c', 't')
        system = seen[0]['messages'][0]['content']
        for word in ('ctrl+Home', 'Return', 'more than twice', 'JSON object only'):
            self.assertIn(word, system)


class MaritimeErrorTests(unittest.TestCase):
    def call(self, code, body, path='/x', retry=False):
        import io, urllib.error
        calls = []
        def fake(req, timeout=0):
            calls.append(req)
            raise urllib.error.HTTPError(req.full_url, code, 'err', {}, io.BytesIO(body))
        with patch.dict('os.environ', {'MARITIME_API_KEY': 'k'}), patch('live.urllib.request.urlopen', side_effect=fake):
            try:
                Live(sleep=lambda s: None).request(path, retry=retry)
            except ValueError as error:
                return error, calls

    def test_machine_limit_keeps_maritimes_message(self):
        """Reliability §4.7: 'You have 5 machines awake' was shown as 'check your key, plan and computer access'."""
        error, _ = self.call(429, b'{"error":"You have 5 machines awake. Your plan permits 5."}')
        self.assertEqual((error.status, error.kind), (429, 'limit'))
        self.assertIn('5 machines awake', str(error))
        self.assertNotIn('Check your key', str(error))

    def test_kinds(self):
        from live import MaritimeError
        self.assertEqual(self.call(422, b'{"detail":[{"msg":"bad coordinate"}]}')[0].kind, 'rejected')
        self.assertIn('bad coordinate', str(self.call(422, b'{"detail":[{"msg":"bad coordinate"}]}')[0]))
        self.assertEqual(self.call(401, b'')[0].kind, 'auth')
        self.assertEqual(self.call(404, b'not here')[0].kind, 'not_found')
        error, calls = self.call(502, b'<html>bad gateway</html>')
        self.assertEqual((error.kind, len(calls), error.message), ('unavailable', 1, ''))
        self.assertIsInstance(error, MaritimeError)

    def test_only_reads_are_retried_on_gateway_errors(self):
        self.assertEqual(len(self.call(502, b'', retry=True)[1]), 3)
        self.assertEqual(len(self.call(503, b'', retry=False)[1]), 1)
        self.assertEqual(len(self.call(422, b'', retry=True)[1]), 1)

    def test_actions_are_never_retried(self):
        import io, urllib.error
        calls = []
        def fake(req, timeout=0):
            calls.append(req)
            raise urllib.error.HTTPError(req.full_url, 502, 'err', {}, io.BytesIO(b''))
        with patch.dict('os.environ', {'MARITIME_API_KEY': 'k'}), patch('live.urllib.request.urlopen', side_effect=fake):
            with self.assertRaises(ValueError):
                Live(sleep=lambda s: None).action('valid', {'action': 'left_click', 'coordinate': [1, 1]})
        self.assertEqual(len([c for c in calls if c.full_url.endswith('/actions')]), 1)


class ScreenServiceTests(unittest.TestCase):
    """Maritime's screenshot service leaks display connections and then answers 502, so Time Machine restarts it."""

    def setUp(self):
        Live.forget_screens()

    def fake(self, broken=False, exec_fails=False, slow=0):
        calls, state = [], {'broken': broken, 'starting': 0}

        def request(path, body=None, binary=False, retry=False):
            kind = path.rsplit('/', 1)[1].split('?')[0]
            calls.append((kind, body))
            if kind == 'exec':
                if exec_fails:
                    raise ValueError('no exec')
                state.update(broken=False, starting=slow)
                return {'exitCode': 0}
            if state['starting']:
                state['starting'] -= 1
                raise MaritimeError(502, 'computer_error', 'unavailable')
            if state['broken']:
                raise MaritimeError(502, 'computer_error', 'unavailable')
            return {'image': 'x', 'mime': 'image/jpeg'} if binary else {'ok': True}

        live = Live(sleep=lambda s: None)
        live.request = request
        return live, calls

    def kinds(self, calls):
        return [k for k, _ in calls]

    def test_a_broken_screen_is_restarted_and_the_picture_taken_again(self):
        live, calls = self.fake(broken=True)
        self.assertEqual(live.capture('pc')['image'], 'x')
        self.assertEqual(self.kinds(calls), ['screenshot', 'exec', 'screenshot', 'screenshot'])   # the first one after exec checks it is back
        self.assertIn('desktopd/server.py', calls[1][1]['command'])

    def test_a_restart_that_cannot_run_keeps_the_original_error(self):
        live, calls = self.fake(broken=True, exec_fails=True)
        with self.assertRaises(MaritimeError):
            live.capture('pc')
        with self.assertRaises(MaritimeError):
            live.capture('pc')
        self.assertEqual(self.kinds(calls).count('exec'), 1)   # not again within the cooldown

    def test_a_failed_action_restarts_the_screen_but_is_not_repeated(self):
        live, calls = self.fake(broken=True)
        with self.assertRaises(MaritimeError):
            live.action('pc', {'action': 'left_click', 'coordinate': [1, 1]})
        self.assertEqual(self.kinds(calls), ['actions', 'exec', 'screenshot'])

    def test_the_live_view_and_the_agent_share_one_restart(self):
        """Both hit the 502 together: the one that did not restart the screen must use the repaired screen, not give up."""
        live, calls = self.fake(broken=True)
        failed, took_turn = threading.Barrier(2), []
        real = live._on_screen

        def both_fail_first(cid, call):
            try:
                return real(cid, call)
            except MaritimeError:
                if threading.get_ident() not in took_turn:
                    took_turn.append(threading.get_ident())
                    failed.wait(5)
                raise
        out = []
        with patch.object(live, '_on_screen', both_fail_first):
            def look():
                try:
                    out.append(live.capture('pc')['image'])
                except Exception as error:
                    out.append(error)
            threads = [threading.Thread(target=look) for _ in range(2)]
            [t.start() for t in threads]
            [t.join(10) for t in threads]
        self.assertEqual(out, ['x', 'x'])
        self.assertEqual(self.kinds(calls).count('exec'), 1)

    def test_an_action_after_a_restart_waits_until_the_screen_is_back(self):
        live, calls = self.fake(slow=3)   # the service answers 502 three more times while it starts
        self.assertTrue(live.restart_screen('pc'))
        live.action('pc', {'action': 'left_click', 'coordinate': [1, 1]})
        self.assertEqual(self.kinds(calls).count('actions'), 1)

    def test_the_screen_is_restarted_before_the_leak_fills_up(self):
        live, calls = self.fake()
        for _ in range(Live.GRAB_LIMIT - 1):
            live.capture('pc')
        live.action('pc', {'action': 'left_click', 'coordinate': [1, 1]})
        self.assertNotIn('exec', self.kinds(calls))
        live.capture('pc')
        self.assertEqual(self.kinds(calls)[-3:], ['exec', 'screenshot', 'screenshot'])
        live.capture('pc')
        self.assertEqual(self.kinds(calls).count('exec'), 1)   # the count starts again


class ReuseTests(unittest.TestCase):
    NO_CAPACITY = b'{"error":"no_capacity","message":"No capacity for a new computer right now. Try again in a minute.","retryAfterS":60}'

    def test_no_capacity_shows_maritimes_sentence_and_reuses_an_awake_computer(self):
        from live import MaritimeError
        import io, urllib.error
        listed = [{'id': 'a', 'name': 'Time Machine / old', 'status': 'ready', 'os': 'linux', 'createdAt': '1'}]
        def fake(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 503, 'err', {}, io.BytesIO(self.NO_CAPACITY))
        with patch.dict('os.environ', {'MARITIME_API_KEY': 'k'}), patch('live.urllib.request.urlopen', side_effect=fake):
            with patch.object(Live, 'computers', return_value=listed):
                got = Live().create_or_reuse('u', 'linux')
                self.assertEqual((got['id'], got['reused']), ('a', True))
                self.assertIn('No capacity for a new computer', got['note'])
            with patch.object(Live, 'computers', return_value=[]):
                with self.assertRaises(MaritimeError) as caught:
                    Live().create_or_reuse('u', 'linux')
        self.assertIn('No capacity for a new computer', str(caught.exception))
        self.assertNotIn('..', str(caught.exception))

    def test_no_capacity_wakes_a_sleeping_task_computer(self):
        from live import MaritimeError
        listed = [{'id': 'old', 'name': 'Time Machine / time-machine-a', 'status': 'sleeping', 'os': 'linux', 'createdAt': '1'},
                  {'id': 'new', 'name': 'Time Machine / time-machine-b', 'status': 'sleeping', 'os': 'linux', 'createdAt': '2'},
                  {'id': 'shop', 'name': 'Time Machine / shopify-demo', 'status': 'sleeping', 'os': 'linux', 'createdAt': '3'}]
        full = MaritimeError(503, 'No capacity for a new computer right now.', 'unavailable')
        woken = []
        def request(path, body=None, binary=False, retry=False):
            woken.append(path.split('/')[-2])
            if woken[-1] == 'new':
                raise MaritimeError(503, 'wake_timeout', 'unavailable')
            return {'status': 'ready'}
        live = Live()
        live.request = request
        with patch.object(Live, 'create', side_effect=full), patch.object(Live, 'computers', return_value=listed):
            got = live.create_or_reuse('u', 'linux')
            self.assertEqual((got['id'], got['reused'], woken), ('old', True, ['new', 'old']))
            self.assertIn('Woke', got['note'])
            with self.assertRaisesRegex(MaritimeError, 'No capacity'):
                live.create_or_reuse('u', 'linux', busy={'old', 'new'})
        limit = MaritimeError(429, 'You have 5 machines awake.', 'limit')
        with patch.object(Live, 'create', side_effect=limit), patch.object(Live, 'computers', return_value=listed):
            with self.assertRaisesRegex(MaritimeError, '5 machines'):
                live.create_or_reuse('u', 'linux')
        self.assertEqual(woken, ['new', 'old'])

    def test_other_503s_do_not_reuse_a_computer(self):
        from live import MaritimeError
        with patch.object(Live, 'create', side_effect=MaritimeError(503, 'upstream down', 'unavailable')), \
                patch.object(Live, 'computers', side_effect=AssertionError('must not look for a spare')):
            with self.assertRaises(MaritimeError):
                Live().create_or_reuse('u', 'linux')

    def test_limit_falls_back_to_an_idle_awake_time_machine_computer(self):
        from live import MaritimeError
        listed = [{'id': 'a', 'name': 'Time Machine / old', 'status': 'ready', 'os': 'linux', 'createdAt': '1'},
                  {'id': 'b', 'name': 'Time Machine / newer', 'status': 'ready', 'os': 'linux', 'createdAt': '2'},
                  {'id': 'c', 'name': 'Time Machine / asleep', 'status': 'sleeping', 'os': 'linux', 'createdAt': '3'},
                  {'id': 'd', 'name': 'someone else', 'status': 'ready', 'os': 'linux', 'createdAt': '4'}]
        limit = MaritimeError(429, 'You have 5 machines awake. Your plan permits 5.', 'limit')
        with patch.object(Live, 'create', side_effect=limit), patch.object(Live, 'computers', return_value=listed):
            got = Live().create_or_reuse('u', 'linux', busy={'b'})
            self.assertEqual((got['id'], got['reused']), ('a', True))
            self.assertIn('5 machines awake', got['note'])
            with self.assertRaises(MaritimeError):
                Live().create_or_reuse('u', 'linux', busy={'a', 'b'})
        with patch.object(Live, 'create', side_effect=MaritimeError(401, 'bad key', 'auth')):
            with self.assertRaises(MaritimeError):
                Live().create_or_reuse('u', 'linux')
