"""Verify inventory calculations and specialist permissions without API calls."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import database
from backend.main import app
from backend.schemas.inventory import InventoryItem

from backend.agents.analytics import create_analytics
from backend.agents.coordinator import create_coordinator
from backend.tools.analytics import summarize_inventory


def item(id, name, quantity, capacity, unit, percent=None):
    return dict(id=id, name=name, remaining_quantity=quantity, capacity=capacity,
                unit=unit, percent=percent)


class AnalyticsTests(unittest.TestCase):
    def test_fullness_unknowns_and_separate_units(self):
        rows = [
            item("1", "Milk", 0, 1000, "mL"),
            item("2", "Milk", 500, 1000, "mL"),
            item("3", "Cheese", None, 10, "oz"),
            item("4", "Sauce", None, None, None, 25),
            item("5", "Flour", 2, 4, "lb"),
        ]
        report = summarize_inventory(rows, 50)
        self.assertEqual([x["id"] for x in report["at_or_below_threshold"]], ["1", "2", "4", "5"])
        self.assertEqual([x["id"] for x in report["unknown_fullness"]], ["3"])
        self.assertEqual(report["known_quantities_by_unit"], {"mL": 500, "lb": 2})
        self.assertEqual(len(report["duplicate_names"][0]), 2)

    def test_specialist_has_only_read_only_calculation(self):
        specialist = create_analytics()
        self.assertEqual([t.name for t in specialist.tools], ["inventory_report", "list_inventory", "search_nutrition", "calculate_recipe", "search_food_prices", "estimate_grocery_cost", "search_bls_prices", "estimate_bls_grocery_cost", "calculate_calorie_goal", "web_search"])
        coordinator = create_coordinator()
        self.assertEqual([t.name for t in coordinator.tools], ["list_inventory", "propose_add_item", "propose_set_quantity", "inspect_receipt", "propose_receipt_items", "ask_analytics", "ask_recipe"])

    def test_report_uses_current_database_and_validates_threshold(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(database, "DB_PATH", Path(directory) / "inventory.db"):
            database.save_inventory([InventoryItem(id="a", name="Milk", unit="mL", capacity=1000, remaining_quantity=250)])
            client = TestClient(app)
            report = client.get("/api/analytics?threshold=25")
            self.assertEqual(report.status_code, 200)
            self.assertEqual(report.json()["at_or_below_threshold"][0]["name"], "Milk")
            self.assertEqual(client.get("/api/analytics?threshold=101").status_code, 422)
            self.assertEqual(client.get("/analytics").status_code, 200)
