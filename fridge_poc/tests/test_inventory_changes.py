"""Chat proposals must be confirmed, validated and protected from stale saves."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import RunConfig, Runner
from agents.testing import ScriptedModel, assistant_message, function_call
from fastapi.testclient import TestClient

from backend import database
from backend.agents.activity import Activity
from backend.agents.coordinator import create_coordinator
from backend.main import app
from backend.schemas.inventory import InventoryItem
from backend.tools.inventory_changes import prepare_add, prepare_quantity, confirm_inventory_change


class InventoryChangeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(database, "DB_PATH", Path(temp.name) / "inventory.db"))
        database.save_inventory([InventoryItem(id="apple", name="Apples", unit="item", remaining_quantity=9)])

    def test_add_preview_and_confirmation_once(self):
        proposal = prepare_add("Milk", "bottle", 1000, "mL", 750)
        self.assertEqual(len(database.read_inventory()), 1)
        client = TestClient(app)
        url = "/api/inventory-proposals/" + proposal["proposal_id"] + "/confirm"
        self.assertEqual(client.post(url).json()["status"], "applied")
        self.assertEqual(client.post(url).json()["status"], "already_applied")
        self.assertEqual(len(database.read_inventory()), 2)
        self.assertEqual(database.read_inventory()[1]["remaining_quantity"], 750)

    def test_update_stale_and_invalid_are_rejected(self):
        proposal = prepare_quantity("apple", 7)
        database.save_inventory([InventoryItem(id="apple", name="Apples", unit="item", remaining_quantity=8)])
        with self.assertRaisesRegex(ValueError, "changed"):
            confirm_inventory_change(proposal["proposal_id"])
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 8)
        for value in (-1, 1.5, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                prepare_quantity("apple", value)

    def test_unrelated_edit_does_not_block_quantity_change(self):
        proposal = prepare_quantity("apple", 7)
        database.save_inventory([
            InventoryItem(id="apple", name="Apples", unit="item", remaining_quantity=9),
            InventoryItem(id="milk", name="Milk", unit="mL", capacity=1000, remaining_quantity=500)])
        self.assertEqual(confirm_inventory_change(proposal["proposal_id"])["status"], "applied")
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 7)

    def test_addition_rejected_after_inventory_replaced(self):
        proposal = prepare_add("Milk", "bottle", 1000, "mL", 750)
        database.save_inventory([InventoryItem(id="milk", name="Milk", unit="mL", capacity=1000, remaining_quantity=750)])
        with self.assertRaisesRegex(ValueError, "changed"):
            confirm_inventory_change(proposal["proposal_id"])

    def test_agent_tool_records_preview(self):
        async def run():
            model = ScriptedModel([
                [function_call("propose_add_item", {"name": "Milk", "container_type": "bottle",
                    "capacity": 1000, "unit": "mL", "remaining_quantity": 750}, call_id="add")],
                [assistant_message("Please confirm the new item.")],
            ])
            activity = Activity()
            agent = create_coordinator(activity)
            agent.model = model
            await Runner.run(agent, "Add milk", hooks=activity, run_config=RunConfig(tracing_disabled=True))
            event = next(e for e in activity.events if e["action"] == "propose_add_item")
            self.assertEqual(json.loads(event["output"])["status"], "awaiting_confirmation")
            self.assertEqual(len(database.read_inventory()), 1)
        asyncio.run(run())
