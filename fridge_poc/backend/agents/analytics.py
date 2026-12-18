"""Analytics specialist: inventory reports, calorie-goal arithmetic and all price lookups. It cannot write."""
from agents import Agent, ModelSettings, WebSearchTool
from openai.types.shared import Reasoning

from backend import config
from backend.tools.analytics import inventory_report
from backend.tools.inventory import list_inventory
from backend.tools.research import search_nutrition, calculate_recipe
from backend.tools.prices import search_food_prices, estimate_grocery_cost
from backend.tools.goals import calculate_calorie_goal
from backend.tools.bls import search_bls_prices, estimate_bls_grocery_cost


def create_analytics():
    return Agent(
        name="Inventory analytics",
        instructions=config.PROJECT_DIR.joinpath("prompts", "analytics.txt").read_text(encoding="utf-8"),
        model=config.CHAT_MODEL,
        tools=[inventory_report, list_inventory, search_nutrition, calculate_recipe, search_food_prices, estimate_grocery_cost, search_bls_prices, estimate_bls_grocery_cost, calculate_calorie_goal, WebSearchTool(search_context_size="low")],
        model_settings=ModelSettings(reasoning=Reasoning(effort="none"),
                                     max_tokens=1400, store=False, timeout=40),
    )
