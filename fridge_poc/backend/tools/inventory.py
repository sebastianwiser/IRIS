"""Read-only inventory capability shared by agents and future integrations."""
from agents import function_tool
from backend import database


@function_tool
def list_inventory() -> list[dict]:
    """Read the current reviewed inventory, including item IDs and quantities."""
    return database.read_inventory()
