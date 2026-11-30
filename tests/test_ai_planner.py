import json
import tempfile
import unittest

from ai_planner import AiPlanner
from core import Store
from planner import Planner
from sessions import Sessions

TOOLS = {'make_widget': {'inputSchema': {'type': 'object'}},
         'scrap_widget': {'description': 'Removes a widget', 'inputSchema': {'type': 'object', 'properties': {'wid': {'type': 'string'}}, 'required': ['wid']}}}


def reply(obj):
    return lambda messages: json.dumps(obj)


class AiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.s = Sessions(Store(self.temp.name))
        self.sid = self.s.create('AI', {'agent': {'recovery': 'logical', 'state': {}}})
        self.eid = self.s.effect(self.sid, 'w', 'external', 'pending', 'make_widget', meta={
            'category': 'create', 'server': 'shop', 'tool': 'make_widget', 'args_redacted': {'color': 'red'},
            'args_hash': 'w', 'response': {'widget': {'id': 'w7'}}})
        self.s.reconcile(self.sid, self.eid, 'completed', 'Reported by the tool')

    def step(self, ai):
        return Planner(self.s, {}, tools=lambda server: TOOLS, ai=ai).plan(self.sid, effects=[self.eid])['steps'][0]

    def test_valid_proposal_becomes_an_ai_step(self):
        ai = AiPlanner(complete=reply({'steps': [{'tool': 'scrap_widget', 'args': {'wid': '{{response.widget.id}}'}}],
                                       'check': None, 'rationale': 'scrap reverses make'}))
        step = self.step(ai)
        self.assertEqual((step['source'], step['needs_approval'], step['call']['args']), ('ai', True, {'wid': 'w7'}))

    def test_ai_literal_is_unsupported(self):
        step = self.step(AiPlanner(complete=reply({'steps': [{'tool': 'scrap_widget', 'args': {'wid': 'w7'}}]})))
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('not recorded', step['note'])

    def test_unknown_tool_or_no_steps_is_none(self):
        self.assertIsNone(AiPlanner(complete=reply({'steps': [{'tool': 'nuke', 'args': {}}]})).propose({}, TOOLS))
        self.assertIsNone(AiPlanner(complete=reply({'steps': []})).propose({}, TOOLS))

    def test_unreachable_model_is_unsupported_with_note(self):
        def down(messages):
            raise RuntimeError('Cannot reach OpenRouter')
        step = self.step(AiPlanner(complete=down))
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('AI planner unavailable', step['note'])

    def test_prompt_carries_only_redacted_data(self):
        seen = {}

        def capture(messages):
            seen['text'] = json.dumps(messages)
            return json.dumps({'steps': []})
        AiPlanner(complete=capture).propose({'tool': 'make_widget', 'server': 'shop', 'args_redacted': {'token': '[redacted]'}}, TOOLS)
        self.assertIn('[redacted]', seen['text'])
        self.assertIn('Never write any other literal', seen['text'])

    def test_check_without_args_is_dropped_and_planning_still_succeeds(self):
        ai = AiPlanner(complete=reply({'steps': [{'tool': 'scrap_widget', 'args': {'wid': '{{response.widget.id}}'}}],
                                       'check': {'tool': 'scrap_widget'}, 'rationale': 'scrap reverses make'}))
        proposal = ai.propose({}, TOOLS)
        self.assertIsNone(proposal['check'])
        self.assertTrue(proposal['rationale'].endswith("(the model's verification step was unusable and was dropped)"))
        step = self.step(ai)
        self.assertEqual(step['source'], 'ai')

    def test_check_with_non_dict_args_is_dropped(self):
        ai = AiPlanner(complete=reply({'steps': [{'tool': 'scrap_widget', 'args': {'wid': '{{response.widget.id}}'}}],
                                       'check': {'tool': 'scrap_widget', 'args': 'x'}, 'rationale': 'r'}))
        proposal = ai.propose({}, TOOLS)
        self.assertIsNone(proposal['check'])
        self.assertIn('was unusable and was dropped', proposal['rationale'])

    def test_non_dict_step_args_is_none(self):
        self.assertIsNone(AiPlanner(complete=reply({'steps': [{'tool': 'scrap_widget', 'args': 'x'}]})).propose({}, TOOLS))

    def test_unhashable_tool_name_is_none(self):
        self.assertIsNone(AiPlanner(complete=reply({'steps': [{'tool': ['scrap_widget'], 'args': {}}]})).propose({}, TOOLS))

    def test_non_string_completion_raises_runtime_error(self):
        with self.assertRaises(RuntimeError):
            AiPlanner(complete=lambda messages: 5).propose({}, TOOLS)


if __name__ == '__main__':
    unittest.main()
