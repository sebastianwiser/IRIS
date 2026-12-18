"""Agent tools that propose inventory additions and quantity corrections for a person to confirm."""
import sqlite3
import uuid

from agents import function_tool
from pydantic import ValidationError

from backend.proposals import INVENTORY_KINDS, proposals
from backend.schemas.inventory import InventoryItem


def prepare_add(name, container_type, capacity, unit, remaining_quantity):
    name = name.strip()
    if not name:
        raise ValueError("Item name cannot be blank.")
    item = InventoryItem(id="item-" + uuid.uuid4().hex, name=name, container_type=container_type,
                         capacity=capacity, unit=unit, remaining_quantity=remaining_quantity)
    if unit == "item" and remaining_quantity is not None and not float(remaining_quantity).is_integer():
        raise ValueError("Item counts must be whole numbers.")
    return proposals.propose("add", item.model_dump())


def prepare_quantity(item_id, remaining_quantity):
    return proposals.propose("set_quantity", {"item_id": item_id, "remaining_quantity": remaining_quantity})


def confirm_inventory_change(proposal_id, receipt_edits=None):
    return proposals.confirm(proposal_id, receipt_edits, kinds=INVENTORY_KINDS)


@function_tool
def propose_add_item(name: str, container_type: str | None, capacity: float | None,
                     unit: str | None, remaining_quantity: float | None) -> dict:
    """Propose one physical item or package. Use null for unknown details; user must confirm."""
    try:
        return prepare_add(name, container_type, capacity, unit, remaining_quantity)
    except (ValueError, ValidationError):
        return {"error": "Invalid item details. Check name, units, capacity and remaining quantity."}
    except sqlite3.Error:
        return {"error": "Could not create the proposal."}


@function_tool
def propose_set_quantity(item_id: str, remaining_quantity: float) -> dict:
    """Propose the new remaining amount in the item's existing unit; user must confirm."""
    try:
        return prepare_quantity(item_id, remaining_quantity)
    except ValueError as exc:
        return {"error": str(exc)}
    except sqlite3.Error:
        return {"error": "Could not create the proposal."}


@function_tool
def propose_receipt_items() -> dict:
    """Prepare one batch of all purchased receipt items. The user must confirm."""
    from backend.tools.receipt import receipt_result
    cache = receipt_result.get()
    result = cache.get("data") if cache else None
    if result is None:
        return {"error": "Read the attached receipt with inspect_receipt first."}
    if not result["items"]:
        return {"error": "No purchased food or drinks were recognized."}
    items, review = [], []
    try:
        for line in result["items"]:
            name = line["name"].strip()
            if not name:
                raise ValueError("A line has no item name.")
            if len(items) + line["count"] > 100:
                raise ValueError("Receipt exceeds 100 packages.")
            for _ in range(line["count"]):
                item = InventoryItem(id="item-" + uuid.uuid4().hex, name=name,
                                     container_type=line["container_type"],
                                     capacity=line["capacity"], unit=line["unit"],
                                     remaining_quantity=line["capacity"],
                                     percent=100 if line["capacity"] is None else None,
                                     name_unknown=line["identification_status"] == "unidentified")
                items.append(item.model_dump())
            review.append({k: line[k] for k in ("receipt_text", "name", "count", "line_price",
                                                "container_type", "capacity", "unit", "size_source", "identification_status", "reason", "price_references", "price_check")})
        stored = proposals.propose("receipt", {"items": items, "review": review})
        return {k: stored[k] for k in ("proposal_id", "status", "operation", "review")}
    except (ValueError, ValidationError):
        return {"error": "The receipt contains invalid item details. Review the receipt and try again."}
    except sqlite3.Error:
        return {"error": "Could not prepare the receipt proposal."}
