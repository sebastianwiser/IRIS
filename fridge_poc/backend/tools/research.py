"""Optional USDA food search and arithmetic for recipe estimates."""
import os
from contextvars import ContextVar
from typing import Literal

import httpx
from agents import function_tool
from pydantic import BaseModel, Field


# Each chat request installs a separate mutable budget. Parallel tool calls
# share it, so they cannot each spend the whole limit.
nutrition_budget = ContextVar("nutrition_budget", default=None)
MAX_NUTRITION_SEARCHES = 8


async def lookup_usda(query: str) -> dict:
    """Search USDA FoodData Central for nutritional values per 100 g.

    Requires USDA_API_KEY. Review the returned food description before matching.
    """
    key = os.getenv("USDA_API_KEY", "").strip()
    if not key or key.startswith("your_"):
        return {"error": "USDA_API_KEY is not configured. Nutrition data is unavailable from USDA."}
    if not query.strip() or len(query) > 120:
        return {"error": "Enter a food name of at most 120 characters."}
    budget = nutrition_budget.get()
    if budget is not None:
        if budget["used"] >= MAX_NUTRITION_SEARCHES:
            return {"error": "USDA lookup limit reached for this request. Use partial results and list the foods not checked."}
        budget["used"] += 1
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                "https://api.nal.usda.gov/fdc/v1/foods/search",
                params={"api_key": key, "query": query, "pageSize": 5},
            )
            response.raise_for_status()
            foods = response.json().get("foods", [])
    except (httpx.HTTPError, ValueError):
        return {"error": "USDA search failed. Try again later."}
    return {"foods": [
        {"description": food.get("description"), "brand": food.get("brandOwner"),
         "source": "https://fdc.nal.usda.gov/food-details/" + str(food.get("fdcId")),
         "nutrients": [
             {"name": n.get("nutrientName"), "value": n.get("value"), "unit": n.get("unitName")}
             for n in food.get("foodNutrients", [])
             if n.get("nutrientName") in ("Energy", "Protein")
         ]}
        for food in foods if food.get("fdcId")
    ], "basis": "Per 100 g. Check nutrient units and the matched food."}


class IngredientEstimate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    amount_g: float | None = Field(ge=0, le=100000, allow_inf_nan=False)
    calories_per_100g: float | None = Field(ge=0, le=2000, allow_inf_nan=False)
    protein_g_per_100g: float | None = Field(ge=0, le=100, allow_inf_nan=False)
    cost: float | None = Field(ge=0, le=10000, allow_inf_nan=False)
    source: str = Field(min_length=1, max_length=500)


def recipe_totals(ingredients: list[IngredientEstimate], servings: int,
                     currency: Literal["USD", "CAD", "EUR", "GBP"]) -> dict:
    """Calculate totals and keep missing values visible."""
    if not 1 <= servings <= 100 or not 1 <= len(ingredients) <= 50:
        raise ValueError("Use 1–100 servings and 1–50 ingredients.")
    def total(field, scale):
        missing = [i.name for i in ingredients if getattr(i, field) is None or (scale and i.amount_g is None)]
        known = sum(getattr(i, field) * (i.amount_g / 100 if scale else 1)
                    for i in ingredients if getattr(i, field) is not None and (not scale or i.amount_g is not None))
        return {"known_total": round(known, 2), "per_serving": round(known / servings, 2),
                "missing": missing, "complete": not missing}
    return {"servings": servings, "currency": currency,
            "calories_kcal": total("calories_per_100g", True),
            "protein_g": total("protein_g_per_100g", True),
            "cost": total("cost", False),
            "ingredients": [i.model_dump() for i in ingredients]}


@function_tool
def calculate_recipe(ingredients: list[IngredientEstimate], servings: int,
                     currency: Literal["USD", "CAD", "EUR", "GBP"]) -> dict:
    """Calculate recipe totals from researched per-100-g values and ingredient costs.

    Cost is for the recipe amount, not the full package. Use null for unknown values including ingredient weights.
    """
    try:
        return recipe_totals(ingredients, servings, currency)
    except ValueError as exc:
        return {"error": str(exc)}


@function_tool
async def search_nutrition(query: str) -> dict:
    """Find USDA foods with nutritional values per 100 g. Requires USDA_API_KEY."""
    return await lookup_usda(query)
