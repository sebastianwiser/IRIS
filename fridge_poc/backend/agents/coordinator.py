"""Configure the coordinator. The SDK manages model and tool turns."""
from agents import Agent, ModelSettings
from openai.types.shared import Reasoning

from backend import config
from backend.tools.inventory import list_inventory
from backend.tools.inventory_changes import propose_add_item, propose_set_quantity, propose_receipt_items
from backend.tools.receipt import inspect_receipt
from backend.agents.analytics import create_analytics
from backend.agents.recipe import create_recipe


def create_coordinator(hooks=None):
    return Agent(
        name="Inventory coordinator",
        instructions=config.CHAT_PROMPT.read_text(encoding="utf-8"),
        model=config.CHAT_MODEL,
        tools=[list_inventory, propose_add_item, propose_set_quantity, inspect_receipt, propose_receipt_items, create_analytics().as_tool(
            tool_name="ask_analytics",
            tool_description="Inventory levels and reports, calorie-goal arithmetic, and all grocery prices and cost estimates.",
            max_turns=config.ANALYTICS_MAX_TURNS, hooks=hooks,
        ), create_recipe().as_tool(
            tool_name="ask_recipe",
            tool_description="Meal and recipe suggestions from inventory, recipe nutrition, and proposed deductions after cooking.",
            max_turns=config.RECIPE_MAX_TURNS, hooks=hooks,
        )],
        model_settings=ModelSettings(reasoning=Reasoning(effort="none"),
                                     max_tokens=900, store=False, timeout=40),
    )
