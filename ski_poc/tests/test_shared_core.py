"""The ski app runs on IRIS: shared model calls, activity log and proposal engine."""
import asyncio
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from agents import Agent, Runner, RunConfig
from agents.testing import ScriptedModel, assistant_message, function_call
from PIL import Image

from iris.activity import Activity
from ski_poc.backend import agent, config, database, vision


class SharedCoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(config, 'DB_PATH', Path(temp.name) / 'test.sqlite3'))
        database.initialize()

    def test_scan_uses_shared_model_call_with_ski_prompt(self):
        buffer = io.BytesIO()
        Image.new('RGB', (8, 6), 'blue').save(buffer, format='PNG')
        reply = {'status': 'completed', 'output': [{'content': [{'type': 'output_text',
                 'text': '```json\n' + json.dumps({'items': [{'item_type': 'snowboard', 'name': 'Blue board', 'description': 'Blue'}]}) + '\n```'}]}]}
        with patch('iris.llm.post', new=AsyncMock(return_value=reply)) as post:
            result = asyncio.run(vision.scan(buffer.getvalue()))
        self.assertEqual(result['items'][0]['item_type'], 'snowboard')
        payload = post.await_args.args[1]
        self.assertFalse(payload['store'])
        self.assertIn('snowboards', payload['input'][0]['content'][0]['text'].lower())

    def test_agent_proposal_is_logged_by_iris_activity_and_saved_by_iris(self):
        async def run():
            model = ScriptedModel([
                [function_call('propose_add_ski', {'item_type': 'ski', 'name': 'Blue skis', 'description': 'Blue pair'}, call_id='add')],
                [assistant_message('Please confirm.')],
            ])
            activity = Activity()
            await Runner.run(Agent(name='test', model=model, tools=[agent.propose_add_ski]), 'Add these skis',
                             hooks=activity, run_config=RunConfig(tracing_disabled=True))
            return activity.events
        events = asyncio.run(run())
        event = next(e for e in events if e['action'] == 'propose_add_ski')
        self.assertEqual(event['status'], 'returned')
        proposal = json.loads(event['output'])
        self.assertEqual(proposal['status'], 'awaiting_confirmation')
        self.assertEqual(database.list_public(), [])  # Nothing saved before confirmation.
        self.assertEqual(database.confirm_proposal(proposal['proposal_id'], None)['status'], 'applied')
        self.assertEqual(database.list_public()[0]['name'], 'Blue skis')

    def test_internal_agent_reads_pickup_details_and_history(self):
        database.add_initial([{'item_type': 'ski', 'name': 'Red skis', 'description': 'Red pair'}])
        ski_id = database.list_public()[0]['id']
        release = database.make_proposal('update', ski_id, {'status': 'found'})
        database.confirm_proposal(release['proposal_id'], {
            'full_name': 'Jane Example', 'phone': '555-0000', 'email': 'jane@example.com', 'lift_ticket': 'AB12'})

        async def run():
            model = ScriptedModel([
                [function_call('list_skis', {}, call_id='l'), function_call('ski_history', {'ski_id': ski_id}, call_id='h')],
                [assistant_message('Jane Example picked them up.')],
            ])
            activity = Activity()
            await Runner.run(Agent(name='test', model=model, tools=[agent.list_skis, agent.ski_history]),
                             'Who picked up the red skis?', hooks=activity, run_config=RunConfig(tracing_disabled=True))
            return activity.events
        events = asyncio.run(run())
        listed = next(e for e in events if e['action'] == 'list_skis')
        history = next(e for e in events if e['action'] == 'ski_history')
        self.assertIn('jane@example.com', listed['output'])
        self.assertIn('Jane Example', history['output'])

    def test_failed_tool_is_marked_failed(self):
        async def run():
            model = ScriptedModel([
                [function_call('propose_update_ski', {'ski_id': 'missing', 'name': 'X'}, call_id='u')],
                [assistant_message('That ski was not found.')],
            ])
            activity = Activity()
            await Runner.run(Agent(name='test', model=model, tools=[agent.propose_update_ski]), 'Rename',
                             hooks=activity, run_config=RunConfig(tracing_disabled=True))
            return activity.events
        event = next(e for e in asyncio.run(run()) if e['action'] == 'propose_update_ski')
        self.assertEqual(event['status'], 'failed')
        self.assertIn('not found', event['detail'])


if __name__ == '__main__':
    unittest.main()
