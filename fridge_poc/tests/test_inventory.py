"""Exercise the real HTTP and SQLite boundary using a temporary database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.main import app


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = patch("backend.database.DB_PATH", Path(self.temp.name) / "inventory.db")
        self.path.start()
        self.addCleanup(self.path.stop)
        self.client = TestClient(app)
        self.item = {"id": "draft-1", "name": "Ketchup", "container_type": "bottle",
                     "capacity": 20, "unit": "oz", "remaining_quantity": 15}

    def save_inventory(self, json):
        revision = self.client.get("/api/inventory").json()["revision"]
        return self.client.put("/api/inventory", json=json, headers={"If-Match": revision})

    def test_save_read_and_resave(self):
        item = self.item
        loose = {"id": "draft-2", "name": "Apple", "unit": "item", "remaining_quantity": 1}
        self.assertEqual(self.save_inventory(json={"items": [item, loose]}).status_code, 200)
        rows = self.client.get("/api/inventory").json()["items"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["remaining_quantity"], 15)
        self.assertEqual(rows[1]["unit"], "item")
        item["remaining_quantity"] = 10
        self.save_inventory(json={"items": [item]})
        rows = self.client.get("/api/inventory").json()["items"]
        self.assertEqual([(r["id"], r["remaining_quantity"]) for r in rows], [("draft-1", 10)])

    def test_bad_submission_preserves_existing_inventory(self):
        self.save_inventory(json={"items": [self.item]})
        for bad in ([self.item, self.item], [self.item | {"remaining_quantity": 21}],
                    [self.item | {"unit": None}], []):
            self.assertEqual(self.save_inventory(json={"items": bad}).status_code, 422)
        self.assertEqual(self.client.get("/api/inventory").json()["items"][0]["remaining_quantity"], 15)

    def test_unknown_and_percentage_are_preserved(self):
        item = {"id": "draft-3", "name": "Unknown jar", "name_unknown": True, "percent": 50}
        self.assertEqual(self.save_inventory(json={"items": [item]}).status_code, 200)
        saved = self.client.get("/api/inventory").json()["items"][0]
        self.assertEqual(saved["percent"], 50)
        self.assertIsNone(saved["remaining_quantity"])
        self.assertTrue(saved["name_unknown"])

    def test_stale_review_cannot_overwrite_recipe_deduction(self):
        from backend.tools.usage import UsageItem, UsageProposal, create_proposal, confirm_proposal
        self.save_inventory(json={"items": [self.item]})
        original = self.client.get("/api/inventory").json()
        proposal = create_proposal(UsageProposal(reason="Lunch", changes=[
            UsageItem(item_id="draft-1", quantity_used=5, unit="oz")]))
        confirm_proposal(proposal["proposal_id"])
        response = self.client.put("/api/inventory", json={"items": [self.item]},
                                   headers={"If-Match": original["revision"]})
        self.assertEqual(response.status_code, 409)
        current = self.client.get("/api/inventory").json()
        self.assertEqual(current["items"][0]["remaining_quantity"], 10)
        self.assertNotEqual(original["revision"], current["revision"])

    def test_unversioned_and_competing_writes_cannot_overwrite(self):
        self.assertEqual(self.client.put("/api/inventory", json={"items": [self.item]}).status_code, 428)
        base = self.client.get("/api/inventory").json()["revision"]
        first = self.client.put("/api/inventory", json={"items": [self.item]}, headers={"If-Match": base})
        second = self.client.put("/api/inventory", json={"items": [self.item | {"name": "Other"}]},
                                 headers={"If-Match": base})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(self.client.get("/api/inventory").json()["items"][0]["name"], "Ketchup")
