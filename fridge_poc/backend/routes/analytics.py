"""Expose the same read-only calculations used by the analytics agent."""
import sqlite3

from fastapi import APIRouter, HTTPException, Query

from backend.database import read_inventory
from backend.tools.analytics import summarize_inventory

router = APIRouter()


@router.get("/api/analytics")
def analytics(threshold: float = Query(default=50, ge=0, le=100)):
    try:
        return summarize_inventory(read_inventory(), threshold)
    except sqlite3.Error as exc:
        raise HTTPException(500, "Could not read the inventory.") from exc
