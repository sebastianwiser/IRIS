"""Exercise the SDK tool loop with a scripted model and temporary data."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import RunConfig, Runner
from agents.testing import ScriptedModel, assistant_message, function_call

from backend import database
from backend.agents.coordinator import create_coordinator
from backend.agents.activity import Activity
from backend.schemas.inventory import InventoryItem


class CoordinatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_requests_and_receives_inventory(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            database, "DB_PATH", Path(directory) / "inventory.db"
        ):
            database.save_inventory([InventoryItem(id="one", name="Butter", unit="oz", remaining_quantity=4)])
            before = database.DB_PATH.read_bytes()
            model = ScriptedModel([
                [function_call("list_inventory", {}, call_id="call_1")],
                [assistant_message("You have 4 oz of butter.")],
            ])
            activity = Activity()
            agent = create_coordinator(activity)
            agent.model = model
            result = await Runner.run(agent, "What do I have?", hooks=activity, run_config=RunConfig(tracing_disabled=True))
            self.assertTrue(any(e["action"] == "list_inventory" and e["status"] == "returned" for e in activity.events))
            self.assertEqual(result.final_output, "You have 4 oz of butter.")
            outputs = [item for item in model.last_call.input if item.get("type") == "function_call_output"]
            self.assertIn("Butter", str(outputs))
            self.assertEqual(database.DB_PATH.read_bytes(), before)
            model.assert_complete()

    async def test_failed_usda_lookup_is_recorded(self):
        from agents import Agent
        from backend.tools.research import search_nutrition
        activity = Activity()
        model = ScriptedModel([
            [function_call("search_nutrition", {"query": "beans"}, call_id="call_2")],
            [assistant_message("USDA is unavailable.")],
        ])
        agent = Agent(name="Recipe", model=model, tools=[search_nutrition])
        with patch.dict("os.environ", {"USDA_API_KEY": ""}):
            await Runner.run(agent, "Find beans", hooks=activity, run_config=RunConfig(tracing_disabled=True))
        event = next(e for e in activity.events if e["action"] == "search_nutrition")
        self.assertEqual(event["status"], "failed")
        self.assertIn("not configured", event["detail"])

    async def test_delegated_specialist_activity(self):
        from agents import Agent
        from backend.tools.analytics import inventory_report
        with tempfile.TemporaryDirectory() as directory, patch.object(
            database, "DB_PATH", Path(directory) / "inventory.db"
        ):
            database.save_inventory([InventoryItem(id="one", name="Butter", unit="oz", capacity=8, remaining_quantity=4)])
            child_model = ScriptedModel([
                [function_call("inventory_report", {"threshold_percent": 50}, call_id="child_call")],
                [assistant_message("Butter is 50% full.")],
            ])
            child = Agent(name="Inventory analytics", model=child_model, tools=[inventory_report])
            model = ScriptedModel([
                [function_call("ask_analytics", {"input": "What's at or below 50%?"}, call_id="parent_call")],
                [assistant_message("Butter is 50% full.")],
            ])
            activity = Activity()
            with patch("backend.agents.coordinator.create_analytics", return_value=child):
                agent = create_coordinator(activity)
            agent.model = model
            await Runner.run(agent, "What's at or below 50%?", hooks=activity, run_config=RunConfig(tracing_disabled=True))
            self.assertTrue(any(e["action"] == "ask_analytics" and e["status"] == "returned" for e in activity.events))
            self.assertTrue(any(e["action"] == "inventory_report" and e["agent"] == "Inventory analytics"
                                and e["status"] == "returned" for e in activity.events))

    async def test_legacy_chat_history_keeps_old_replies(self):
        import sqlite3
        from contextlib import closing
        from backend import chat_database
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    CREATE TABLE chats(id INTEGER PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE turns(id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, question TEXT NOT NULL, answer TEXT NOT NULL);
                    INSERT INTO chats(id) VALUES (1);
                    INSERT INTO turns(chat_id, question, answer) VALUES (1, 'Old question', 'Old answer');
                """)
            with patch.object(chat_database, "DB_PATH", path):
                chat = chat_database.get_chat(1)
                self.assertEqual(chat["turns"][0]["answer"], "Old answer")
                self.assertIsNone(chat["turns"][0]["activity"])
                chat_database.save_turn(1, chat["revision"], "New", "Answer",
                                        [{"action": "list_inventory", "status": "returned"}])
                self.assertEqual(chat_database.get_chat(1)["turns"][1]["activity"][0]["action"], "list_inventory")
