"""Recipe specialist with read-only inventory and narrowly scoped research tools."""
from agents import Agent, ModelSettings, WebSearchTool
from openai.types.shared import Reasoning

from backend import config
from backend.tools.inventory import list_inventory
from backend.tools.research import calculate_recipe, search_nutrition
from backend.tools.usage import propose_recipe_usage
from backend.tools.inventory_changes import propose_add_item, propose_set_quantity


def create_recipe():
    return Agent(
        name="Recipe specialist",
        instructions=config.PROJECT_DIR.joinpath("prompts", "recipe.txt").read_text(encoding="utf-8"),
        model=config.CHAT_MODEL,
        tools=[list_inventory, search_nutrition, calculate_recipe, propose_recipe_usage, propose_add_item, propose_set_quantity,
               WebSearchTool(search_context_size="low")],
        model_settings=ModelSettings(reasoning=Reasoning(effort="none"),
                                     max_tokens=1400, store=False, timeout=60),
    )
