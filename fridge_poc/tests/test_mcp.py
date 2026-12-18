"""MCP uses the same inventory and requires confirmation before deductions."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend import database
from backend.mcp_server import deduct_inventory, list_inventory, server
from backend.schemas.inventory import InventoryItem
from backend.tools.usage import UsageItem


class MCPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(database, "DB_PATH", Path(temp.name) / "inventory.db"))
        database.save_inventory([InventoryItem(id="apple", name="Apples", unit="item", remaining_quantity=9)])

    async def test_tools_and_confirmed_update_use_same_database(self):
        tools = await server.list_tools()
        self.assertEqual({tool.name for tool in tools}, {"list_inventory", "inventory_overview", "deduct_inventory"})
        self.assertEqual(list_inventory()["items"][0]["remaining_quantity"], 9)
        context = SimpleNamespace(elicit=AsyncMock(return_value=SimpleNamespace(
            action="accept", data=SimpleNamespace(confirm=True))))
        result = await deduct_inventory("Snack", [UsageItem(item_id="apple", quantity_used=2, unit="item")], context)
        self.assertEqual(result["status"], "applied")
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 7)
        self.assertIn("9.0 → 7.0", context.elicit.call_args.args[0])

    async def test_declined_or_unsupported_confirmation_does_not_modify(self):
        for response in [SimpleNamespace(action="decline", data=None),
                         SimpleNamespace(action="accept", data=SimpleNamespace(confirm=False))]:
            context = SimpleNamespace(elicit=AsyncMock(return_value=response))
            result = await deduct_inventory("Snack", [UsageItem(item_id="apple", quantity_used=2, unit="item")], context)
            self.assertEqual(result["status"], "not_applied")
        context = SimpleNamespace(elicit=AsyncMock(side_effect=RuntimeError("unsupported")))
        result = await deduct_inventory("Snack", [UsageItem(item_id="apple", quantity_used=2, unit="item")], context)
        self.assertEqual(result["status"], "not_applied")
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 9)

    async def test_inventory_change_during_confirmation_is_rejected(self):
        async def approve_after_change(*args, **kwargs):
            database.save_inventory([InventoryItem(id="apple", name="Apples", unit="item", remaining_quantity=8)])
            return SimpleNamespace(action="accept", data=SimpleNamespace(confirm=True))
        context = SimpleNamespace(elicit=AsyncMock(side_effect=approve_after_change))
        result = await deduct_inventory("Snack", [UsageItem(item_id="apple", quantity_used=2, unit="item")], context)
        self.assertEqual(result["status"], "not_applied")
        self.assertEqual(database.read_inventory()[0]["remaining_quantity"], 8)
