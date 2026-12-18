"""Test calculations, missing inputs and research access without live requests."""
import unittest
from unittest.mock import patch
import httpx

from backend.agents.recipe import create_recipe
from backend.tools.research import IngredientEstimate, recipe_totals, lookup_usda


class RecipeTests(unittest.IsolatedAsyncioTestCase):
    def ingredient(self, **values):
        return IngredientEstimate(**({"name": "beans", "amount_g": 200, "calories_per_100g": 100,
                                      "protein_g_per_100g": 5, "cost": 1.20,
                                      "source": "https://example.org"} | values))

    async def test_recipe_calculations_and_incomplete_values(self):
        result = recipe_totals([self.ingredient(), self.ingredient(name="cheese", amount_g=None,
                               calories_per_100g=300, cost=None)], 2, "USD")
        self.assertEqual(result["calories_kcal"]["known_total"], 200)
        self.assertEqual(result["calories_kcal"]["per_serving"], 100)
        self.assertEqual(result["calories_kcal"]["missing"], ["cheese"])
        self.assertFalse(result["cost"]["complete"])
        self.assertEqual(result["cost"]["known_total"], 1.2)

    async def test_invalid_servings_and_agent_access(self):
        with self.assertRaises(ValueError):
            recipe_totals([self.ingredient()], 0, "USD")
        agent = create_recipe()
        self.assertEqual([getattr(t, "name", type(t).__name__) for t in agent.tools],
                         ["list_inventory", "search_nutrition", "calculate_recipe", "propose_recipe_usage", "propose_add_item", "propose_set_quantity", "web_search"])

    async def test_missing_usda_key_returns_explanation(self):
        with patch.dict("os.environ", {"USDA_API_KEY": ""}):
            self.assertIn("not configured", (str(await lookup_usda("beans"))))

    async def test_usda_search_returns_sources_without_exposing_key(self):
        def handler(request):
            self.assertEqual(request.url.params["query"], "beans")
            return httpx.Response(200, json={"foods": [
                {"fdcId": 42, "description": "Beans", "foodNutrients": [
                    {"nutrientName": "Energy", "value": 90, "unitName": "KCAL"}]}]})
        real_client = httpx.AsyncClient
        def fake_client(**kwargs):
            return real_client(transport=httpx.MockTransport(handler), **kwargs)
        with patch.dict("os.environ", {"USDA_API_KEY": "secret"}), patch(
                "backend.tools.research.httpx.AsyncClient", side_effect=fake_client):
            result = await lookup_usda("beans")
            self.assertIn("food-details/42", result["foods"][0]["source"])
            self.assertEqual(result["foods"][0]["nutrients"][0]["value"], 90)
            self.assertNotIn("secret", str(result))

    async def test_parallel_searches_share_request_budget(self):
        import asyncio
        from backend.tools.research import MAX_NUTRITION_SEARCHES, nutrition_budget
        calls = []
        def handler(request):
            calls.append(request.url.params["query"])
            return httpx.Response(200, json={"foods": []})
        real_client = httpx.AsyncClient
        def fake_client(**kwargs):
            return real_client(transport=httpx.MockTransport(handler), **kwargs)
        token = nutrition_budget.set({"used": 0})
        try:
            with patch.dict("os.environ", {"USDA_API_KEY": "test"}), patch(
                    "backend.tools.research.httpx.AsyncClient", side_effect=fake_client):
                results = await asyncio.gather(*(lookup_usda(f"food {n}") for n in range(50)))
            self.assertEqual(len(calls), MAX_NUTRITION_SEARCHES)
            self.assertEqual(sum("limit reached" in r.get("error", "") for r in results), 42)
        finally:
            nutrition_budget.reset(token)
