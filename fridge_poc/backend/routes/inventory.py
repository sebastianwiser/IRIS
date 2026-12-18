"""HTTP boundary between the browser and the inventory database."""
import logging
import sqlite3
from fastapi import APIRouter, HTTPException, Header, Body
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from backend import database
from backend.schemas.inventory import Inventory

router = APIRouter()
log = logging.getLogger(__name__)


@router.put("/api/inventory")
def save_inventory(inventory: Inventory, if_match: str | None = Header(default=None)):
    if if_match is None:
        raise HTTPException(status_code=428, detail="Reload the inventory before saving.")
    try:
        revision = database.save_inventory(inventory.items, if_match)
    except database.InventoryConflict as exc:
        raise HTTPException(status_code=409, detail="Inventory changed elsewhere. Reload saved inventory before editing.") from exc
    except sqlite3.Error as exc:
        log.exception("Could not save inventory")
        raise HTTPException(status_code=500, detail="Could not save inventory. Please try again.") from exc
    return {"saved": len(inventory.items), "revision": revision}


@router.get("/api/inventory")
def get_inventory():
    try:
        items, revision = database.read_snapshot()
        return {"items": items, "revision": revision}
    except sqlite3.Error as exc:
        log.exception("Could not read inventory")
        raise HTTPException(status_code=500, detail="Could not read inventory.") from exc


@router.post("/api/usage/{proposal_id}/confirm")
def confirm_usage(proposal_id: str):
    from backend.tools.usage import confirm_proposal
    try:
        return confirm_proposal(proposal_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Could not update inventory.") from exc


class ReceiptEdit(BaseModel):
    include: bool
    name: str = Field(min_length=1, max_length=150)
    container_type: str | None = Field(default=None, max_length=25)
    capacity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Literal["mg", "g", "kg", "mL", "L", "oz", "fl_oz", "lb", "item"] | None = None
    name_unknown: bool = False

    @model_validator(mode="after")
    def valid_count(self):
        if self.unit == "item" and self.capacity is not None and not self.capacity.is_integer():
            raise ValueError("Package counts must be whole numbers.")
        return self


@router.post("/api/inventory-proposals/{proposal_id}/confirm")
def confirm_inventory_proposal(proposal_id: str, receipt_edits: list[ReceiptEdit] | None = Body(default=None)):
    from backend.tools.inventory_changes import confirm_inventory_change
    try:
        return confirm_inventory_change(proposal_id, receipt_edits)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Could not update inventory.") from exc
