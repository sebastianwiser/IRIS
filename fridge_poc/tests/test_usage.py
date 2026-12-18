"""Recipe deductions are previewed, atomic and safe to retry."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import database
from backend.schemas.inventory import InventoryItem
from backend.tools.usage import UsageItem, UsageProposal, create_proposal, confirm_proposal


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.enterContext(patch.object(database, "DB_PATH", Path(self.temp.name) / "inventory.db"))
        database.save_inventory([
            InventoryItem(id="a", name="Apples", unit="item", remaining_quantity=9),
            InventoryItem(id="b", name="Milk", unit="mL", capacity=1000, remaining_quantity=500),
        ])

    def test_preview_and_retry_are_safe(self):
        proposal = create_proposal(UsageProposal(reason="Breakfast", changes=[
            UsageItem(item_id="a", unit="item", quantity_used=2),
            UsageItem(item_id="b", unit="mL", quantity_used=100),
        ]))
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 9)
        self.assertEqual(confirm_proposal(proposal["proposal_id"])["status"], "applied")
        self.assertEqual(confirm_proposal(proposal["proposal_id"])["status"], "already_applied")
        self.assertEqual([x["remaining_quantity"] for x in database.read_inventory()], [7, 400])

    def test_stale_second_item_rolls_back_all(self):
        proposal = create_proposal(UsageProposal(reason="Breakfast", changes=[
            UsageItem(item_id="a", unit="item", quantity_used=2),
            UsageItem(item_id="b", unit="mL", quantity_used=100),
        ]))
        database.save_inventory([
            InventoryItem(id="a", name="Apples", unit="item", remaining_quantity=9),
            InventoryItem(id="b", name="Milk", unit="mL", capacity=1000, remaining_quantity=400),
        ])
        with self.assertRaisesRegex(ValueError, "changed"):
            confirm_proposal(proposal["proposal_id"])
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 9)

    def test_reject_unknown_mismatch_and_fractional_count(self):
        for change in [UsageItem(item_id="a", unit="g", quantity_used=1),
                       UsageItem(item_id="a", unit="item", quantity_used=1.5),
                       UsageItem(item_id="a", unit="item", quantity_used=100),
                       UsageItem(item_id="missing", unit="item", quantity_used=1)]:
            with self.assertRaises(ValueError):
                create_proposal(UsageProposal(reason="Food", changes=[change]))

    def test_sdk_tool_proposal_is_visible_and_does_not_deduct(self):
        import asyncio
        import json
        from agents import Agent, RunConfig, Runner
        from agents.testing import ScriptedModel, assistant_message, function_call
        from backend.agents.activity import Activity
        from backend.tools.usage import propose_recipe_usage

        async def run():
            model = ScriptedModel([
                [function_call("propose_recipe_usage", {"reason": "Snack", "changes": [
                    {"item_id": "a", "unit": "item", "quantity_used": 2}]}, call_id="usage")],
                [assistant_message("Please confirm the proposed deduction.")],
            ])
            agent = Agent(name="Recipe", model=model, tools=[propose_recipe_usage])
            activity = Activity()
            await Runner.run(agent, "I made it", hooks=activity, run_config=RunConfig(tracing_disabled=True))
            event = next(e for e in activity.events if e["action"] == "propose_recipe_usage")
            proposal = json.loads(event["output"])
            self.assertEqual(proposal["status"], "awaiting_confirmation")
            self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 9)
        asyncio.run(run())
