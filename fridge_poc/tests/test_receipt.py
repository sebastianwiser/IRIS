"""Receipt tool, review and atomic inventory updates with no live model calls."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from agents.testing import ScriptedModel, assistant_message, function_call
from fastapi.testclient import TestClient
from PIL import Image

from backend import chat_database, database
from backend.agents.coordinator import create_coordinator
from backend.main import app
from backend.schemas.inventory import InventoryItem
from backend.tools import prices

LINE = {"receipt_text": "FROZEN BLUEBERRIES", "name": "Blueberries", "count": 2,
        "line_price": 8.0, "container_type": "bag", "capacity": 1, "unit": "lb",
        "size_source": "estimated", "identification_status": "possible", "reason": "Abbreviated"}


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for module, filename in [(database, "inventory.db"), (chat_database, "chat.db"), (prices, "prices.db")]:
            self.enterContext(patch.object(module, "DB_PATH" if module is not prices else "PRICE_DB",
                                           Path(temp.name) / filename))
        database.save_inventory([InventoryItem(id="old", name="Blueberries", unit="lb", remaining_quantity=2)])
        self.client = TestClient(app)

    def photo(self):
        output = io.BytesIO()
        Image.new("RGB", (20, 30), "white").save(output, format="JPEG")
        return output.getvalue()

    def run_receipt(self):
        model = ScriptedModel([
            [function_call("inspect_receipt", {}, call_id="read")],
            [function_call("propose_receipt_items", {}, call_id="propose")],
            [assistant_message("Review the receipt purchases.")],
        ])
        agent = create_coordinator()
        agent.model = model
        with patch("backend.services.chat_service.create_coordinator", return_value=agent), \
             patch("backend.adapters.openai.count_tokens", new=AsyncMock(return_value=100)), \
             patch("backend.adapters.astra.analyze_image", new=AsyncMock(return_value=(json.dumps({"items": [LINE]}), {}))):
            response = self.client.post("/api/chat/receipt", data={"question": "Add these"},
                                        files={"file": ("receipt.jpg", self.photo(), "image/jpeg")})
        self.assertEqual(response.status_code, 200)
        messages = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(messages[-1]["type"], "answer", messages[-1])
        event = next(e for e in messages[-1]["activity"] if e["action"] == "propose_receipt_items")
        return json.loads(event["output"])

    def test_receipt_preview_edits_and_confirmation_are_atomic(self):
        result = self.run_receipt()
        self.assertEqual(result["review"][0]["count"], 2)
        self.assertEqual(len(database.read_inventory()), 1)
        edits = [{"include": True, "name": "Frozen blueberries", "container_type": "bag",
                  "capacity": 2, "unit": "lb", "name_unknown": False}]
        url = "/api/inventory-proposals/" + result["proposal_id"] + "/confirm"
        self.assertEqual(self.client.post(url, json=edits).json()["status"], "applied")
        self.assertEqual(self.client.post(url, json=edits).json()["status"], "already_applied")
        items = database.read_inventory()
        self.assertEqual(len(items), 3)
        self.assertEqual([x["capacity"] for x in items if x["id"] != "old"], [2, 2])
        self.assertEqual([x["remaining_quantity"] for x in items if x["id"] != "old"], [2, 2])
        self.assertTrue(all(x["percent"] is None for x in items if x["id"] != "old"))

    def test_stale_receipt_does_not_overwrite_existing_inventory(self):
        result = self.run_receipt()
        database.save_inventory([InventoryItem(id="old", name="Blueberries", unit="lb", remaining_quantity=1)])
        response = self.client.post("/api/inventory-proposals/" + result["proposal_id"] + "/confirm")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(database.read_inventory()), 1)

    def test_invalid_image_is_rejected_without_model_call(self):
        with patch("backend.adapters.astra.analyze_image", new=AsyncMock()) as model:
            response = self.client.post("/api/chat/receipt", data={"question": "Add"},
                                        files={"file": ("receipt.jpg", b"bad", "image/jpeg")})
            self.assertEqual(response.status_code, 400)
            model.assert_not_called()

    def test_invalid_edits_do_not_partially_save(self):
        result = self.run_receipt()
        url = "/api/inventory-proposals/" + result["proposal_id"] + "/confirm"
        invalid = [{"include": True, "name": "Blueberries", "container_type": "bag",
                    "capacity": 1.5, "unit": "item", "name_unknown": False}]
        self.assertEqual(self.client.post(url, json=invalid).status_code, 422)
        self.assertEqual(len(database.read_inventory()), 1)
        excluded = [invalid[0] | {"include": False, "capacity": 1}]
        self.assertEqual(self.client.post(url, json=excluded).status_code, 409)
        self.assertEqual(len(database.read_inventory()), 1)

    def test_unknown_package_size_keeps_fullness_without_invented_amount(self):
        with patch.dict(LINE, {"capacity": None, "unit": None, "size_source": "unknown"}):
            result = self.run_receipt()
        url = "/api/inventory-proposals/" + result["proposal_id"] + "/confirm"
        self.assertEqual(self.client.post(url).json()["status"], "applied")
        added = [row for row in database.read_inventory() if row["id"] != "old"]
        self.assertTrue(all(row["remaining_quantity"] is None and row["percent"] == 100 for row in added))
