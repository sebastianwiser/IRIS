"""Fridge rules for the IRIS proposal engine.

IRIS stores proposals, runs the transaction, checks for conflicts and applies
each confirmed change once. These handlers decide what a valid fridge change is,
what state its preview depends on and how to write it.

Conflict rule: a change to existing items depends on those items' rows, so
unrelated edits do not block it. A new item depends on the whole inventory: a
rescan saved after the preview may already contain it, so any change blocks it.
"""
import math

from iris.proposals import Handler, Proposals

from backend import database
from backend.schemas.inventory import InventoryItem

INSERT = """INSERT INTO inventory_items
    (id, name, container_type, capacity, unit, remaining_quantity, percent, name_unknown)
    VALUES (:id, :name, :container_type, :capacity, :unit, :remaining_quantity, :percent, :name_unknown)"""


def _rows(db, item_ids):
    """The fields a quantity preview was based on, for each affected item."""
    rows = (db.execute("SELECT name, unit, remaining_quantity FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
            for item_id in item_ids)
    return [dict(row) if row else None for row in rows]


def _no_edits(data):
    if data is not None:
        raise ValueError("This proposal does not support receipt edits.")


class FridgeHandler(Handler):
    conflict_message = "Inventory changed since the preview. Ask for a new proposal."


class AddItem(FridgeHandler):
    """One new physical item or package. The payload is a validated InventoryItem dict."""
    def prepare(self, db, item):
        return {"operation": "add", "item": item}

    def snapshot(self, db, details):
        return database.snapshot(db)[1]

    def apply(self, db, details, data):
        _no_edits(data)
        db.execute(INSERT, details["item"])


class SetQuantity(FridgeHandler):
    """Correct the remaining amount of one item, in its existing unit."""
    def prepare(self, db, payload):
        item_id, remaining = payload["item_id"], payload["remaining_quantity"]
        if not math.isfinite(remaining) or remaining < 0:
            raise ValueError("Remaining quantity must be a finite nonnegative number.")
        row = db.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise ValueError("Item not found. Refresh the inventory.")
        if row["unit"] is None:
            raise ValueError("The item's unit is unknown. Edit the item to set a unit first.")
        if row["capacity"] is not None and remaining > row["capacity"]:
            raise ValueError("Remaining quantity cannot exceed capacity.")
        if row["unit"] == "item" and not float(remaining).is_integer():
            raise ValueError("Item counts must be whole numbers.")
        return {"operation": "set_quantity", "item_id": item_id, "name": row["name"], "unit": row["unit"],
                "before": row["remaining_quantity"], "after": remaining}

    def snapshot(self, db, details):
        return _rows(db, [details["item_id"]])

    def apply(self, db, details, data):
        _no_edits(data)
        db.execute("UPDATE inventory_items SET remaining_quantity = ?, percent = NULL WHERE id = ?",
                   (details["after"], details["item_id"]))


class RecipeUsage(FridgeHandler):
    """Deduct ingredients after cooking. The payload is a validated UsageProposal."""
    def prepare(self, db, proposal):
        changes = []
        for change in proposal.changes:
            row = db.execute("SELECT * FROM inventory_items WHERE id = ?", (change.item_id,)).fetchone()
            if row is None or row["remaining_quantity"] is None or row["unit"] != change.unit:
                raise ValueError("Item missing, quantity unknown, or unit does not match.")
            if change.quantity_used > row["remaining_quantity"]:
                raise ValueError("Not enough inventory for this deduction.")
            if change.unit == "item" and not change.quantity_used.is_integer():
                raise ValueError("Item counts must be whole numbers.")
            changes.append({"item_id": change.item_id, "name": row["name"], "unit": row["unit"],
                            "before": row["remaining_quantity"], "used": change.quantity_used,
                            "after": round(row["remaining_quantity"] - change.quantity_used, 8)})
        return {"reason": proposal.reason, "changes": changes}

    def snapshot(self, db, details):
        return _rows(db, [change["item_id"] for change in details["changes"]])

    def apply(self, db, details, data):
        for change in details["changes"]:
            db.execute("UPDATE inventory_items SET remaining_quantity = ?, percent = NULL WHERE id = ?",
                       (change["after"], change["item_id"]))


class Receipt(FridgeHandler):
    """A batch of purchased packages. The person may edit or exclude lines when confirming."""
    def prepare(self, db, payload):
        return {"operation": "receipt", "items": payload["items"], "review": payload["review"]}

    def snapshot(self, db, details):
        return database.snapshot(db)[1]

    def apply(self, db, details, edits):
        if edits is not None:
            if len(edits) != len(details["review"]):
                raise ValueError("Receipt lines changed. Rescan and try again.")
            updated, offset = [], 0
            for line, edit in zip(details["review"], edits):
                originals = details["items"][offset:offset + line["count"]]
                offset += line["count"]
                if not edit.include:
                    continue
                name = edit.name.strip()
                if not name:
                    raise ValueError("Item name cannot be blank.")
                for original in originals:
                    # New packages are recorded as full.
                    data = {**original, "name": name, "container_type": edit.container_type,
                            "capacity": edit.capacity, "unit": edit.unit, "remaining_quantity": edit.capacity,
                            "percent": 100 if edit.capacity is None else None, "name_unknown": edit.name_unknown}
                    updated.append(InventoryItem.model_validate(data).model_dump())
            if not updated:
                raise ValueError("Select at least one item.")
            details = {**details, "items": updated}
        db.executemany(INSERT, details["items"])
        return details


# Confirmation endpoints may apply only the kinds they are responsible for.
INVENTORY_KINDS = {"add", "set_quantity", "receipt"}
USAGE_KINDS = {"recipe_usage"}

# connect is looked up on each call, so tests can point DB_PATH at a temporary file.
proposals = Proposals(lambda: database.connect(), {
    "add": AddItem(), "set_quantity": SetQuantity(), "recipe_usage": RecipeUsage(), "receipt": Receipt(),
})
