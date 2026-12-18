"""Fit this conversation into the input budget without splitting a question and answer."""
import json

from agents import Runner  # Kept available for the existing test adapter.
from iris.agent import run_agent
from backend.agents.coordinator import create_coordinator
from backend.agents.activity import Activity
from backend.agents.analytics import create_analytics
from backend.agents.recipe import create_recipe
from backend.tools.research import nutrition_budget
from backend.tools.receipt import receipt_image, receipt_result

from backend import config
from backend.adapters import openai


class InputTooLarge(Exception):
    pass


async def build_input(rows, turns, question):
    fields = ("name", "container_type", "capacity", "unit", "remaining_quantity", "percent", "name_unknown")
    inventory = [{k: row[k] for k in fields if row[k] is not None} for row in rows]
    instructions = config.CHAT_PROMPT.read_text(encoding="utf-8")

    def messages(start):
        context = {"inventory": inventory, "history": turns[start:], "question": question}
        return [
            {"role": "developer", "content": instructions},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False, separators=(",", ":"))},
        ]

    async def fits(start):
        return await openai.count_tokens(config.CHAT_MODEL, messages(start)) <= config.CHAT_INPUT_LIMIT

    # Usually the whole chat fits. Once full, binary search for the earliest
    # complete turn we can keep, always including the inventory and new question.
    if await fits(0):
        return messages(0)
    if not turns or not await fits(len(turns)):
        raise InputTooLarge
    left, right = 0, len(turns)
    while right - left > 1:
        middle = (left + right) // 2
        if await fits(middle):
            right = middle
        else:
            left = middle
    return messages(right)


async def answer_question(rows, turns, question, agent_name="coordinator"):
    messages = await build_input(rows, turns, question)
    # The token check above includes the current inventory as a conservative
    # allowance. The model receives inventory through the tool when it needs it.
    context = json.loads(messages[1]["content"])
    del context["inventory"]
    context["receipt_attached"] = receipt_image.get() is not None
    activity = Activity()
    activity.add("Application", "Read inventory for token budget", "completed")
    activity.add("Application", "Count input tokens with OpenAI", "completed",
                 "Inventory, instructions and conversation were sent for counting.")
    agent = {"coordinator": lambda: create_coordinator(activity),
             "analytics": create_analytics, "recipe": create_recipe}[agent_name]()
    token = nutrition_budget.set({"used": 0})
    receipt_token = receipt_result.set({"data": None})
    try:
        result = await run_agent(
            agent,
            json.dumps(context, ensure_ascii=False),
            max_turns={"coordinator": config.COORDINATOR_MAX_TURNS, "analytics": config.ANALYTICS_MAX_TURNS,
                       "recipe": config.RECIPE_MAX_TURNS}[agent_name], activity=activity,
        )
    finally:
        nutrition_budget.reset(token)
        receipt_result.reset(receipt_token)
    answer = result.final_output
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("No answer")
    return answer, activity.events
