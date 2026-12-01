import unittest
from unittest.mock import patch
from live import Live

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

    def test_unusable_twice_raises_clear_value_error(self):
        for bad in (None, '', 'no json here'):
            with self.assertRaisesRegex(ValueError, 'did not return a usable action') as ctx:
                self.ask(bad)
            self.assertEqual(len(ctx.exception.calls), 2)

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
