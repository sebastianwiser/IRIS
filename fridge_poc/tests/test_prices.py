"""Test historical prices and goal arithmetic with an isolated price database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.tools import prices
from backend.tools.prices import ShoppingLine
from backend.agents.analytics import create_analytics


class PriceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(prices, "PRICE_DB", Path(temp.name) / "prices.db"))

    def test_usda_catalog_and_cost(self):
        result = prices.find_prices("apples")
        apple = next(row for row in result["matches"] if row["name"] == "Apples" and row["form"] == "Fresh")
        self.assertEqual(apple["year"], 2023)
        self.assertEqual(apple["price_unit"], "per pound")
        estimate = prices.estimate_shopping([ShoppingLine(price_id=apple["id"], quantity=2, unit="pound")])
        self.assertTrue(estimate["complete"])
        self.assertEqual(estimate["known_total"], round(2 * apple["price"], 2))
        self.assertIn("2023", estimate["note"])

    def test_missing_and_wrong_units_are_not_treated_as_zero(self):
        apple = prices.find_prices("apples")["matches"][0]
        result = prices.estimate_shopping([
            ShoppingLine(price_id=apple["id"], quantity=1, unit="g"),
            ShoppingLine(price_id=999999, quantity=1, unit="pound"),
        ])
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["missing"]), 2)
        self.assertEqual(result["known_total"], 0)

    def test_agent_has_read_only_tools(self):
        names = [tool.name for tool in create_analytics().tools]
        self.assertIn("calculate_calorie_goal", names)
        self.assertIn("search_nutrition", names)
        self.assertIn("search_food_prices", names)
        self.assertNotIn("propose_recipe_usage", names)
