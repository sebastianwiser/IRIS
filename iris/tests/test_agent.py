"""Exercise the shared runner with an actual SDK tool call, without an API call."""
import asyncio
import unittest
from agents import Agent, RunHooks, function_tool
from agents.testing import ScriptedModel, assistant_message, function_call
from iris.agent import run_agent


@function_tool
def read_items() -> str:
    """Return sample inventory."""
    return 'one item'


class Activity(RunHooks):
    def __init__(self):
        self.tools = []

    async def on_tool_end(self, context, agent, tool, result):
        self.tools.append(tool.name)


class AgentTests(unittest.TestCase):
    def test_domain_agent_runs_approved_tool_with_activity(self):
        async def run():
            model = ScriptedModel([[function_call('read_items', {}, call_id='read')], [assistant_message('One item.')]])
            agent = Agent(name='test', model=model, tools=[read_items])
            activity = Activity()
            result = await run_agent(agent, 'What is in inventory?', activity=activity, max_turns=3)
            self.assertEqual(result.final_output, 'One item.')
            self.assertEqual(activity.tools, ['read_items'])
        asyncio.run(run())
