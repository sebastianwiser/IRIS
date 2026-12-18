"""Activity must report tool failures as failed, not as successful returns."""
import asyncio
import unittest

from agents import RunConfig, Runner
from agents.testing import ScriptedModel, assistant_message, function_call

from backend.agents.activity import Activity
from backend.agents.analytics import create_analytics


class ActivityTests(unittest.TestCase):
    def test_invalid_tool_input_is_marked_failed_with_reason(self):
        async def run():
            model = ScriptedModel([
                [function_call("calculate_calorie_goal", {"daily_calories": 2000, "days": 0}, call_id="goal")],
                [assistant_message("Please give a number of days.")],
            ])
            activity = Activity()
            agent = create_analytics()
            agent.model = model
            await Runner.run(agent, "Calories for 0 days", hooks=activity,
                             run_config=RunConfig(tracing_disabled=True))
            event = next(e for e in activity.events if e["action"] == "calculate_calorie_goal")
            self.assertEqual(event["status"], "failed")
            self.assertIn("1–366 days", event["detail"])
            self.assertIn("input", event)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
