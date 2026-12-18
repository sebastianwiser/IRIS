"""SQLite storage. Routes use these functions and don't depend on SQL details."""
import sqlite3
import hashlib
import json
from contextlib import closing
from backend.config import PROJECT_DIR
from backend.schemas.inventory import InventoryItem

DB_PATH = PROJECT_DIR / "data" / "inventory.db"


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS inventory_items (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            container_type TEXT,
            capacity REAL,
            unit TEXT,
            remaining_quantity REAL,
            percent REAL,
            name_unknown INTEGER NOT NULL DEFAULT 0
        );
    """)
    # Agent proposals live in IRIS's iris_proposals table in this same file.
    return connection


class InventoryConflict(Exception):
    """The inventory changed after the browser loaded its draft."""


def snapshot(db):
    rows = [dict(row) for row in db.execute("SELECT * FROM inventory_items ORDER BY id")]
    for row in rows:
        row["name_unknown"] = bool(row["name_unknown"])
    encoded = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return rows, hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def save_inventory(items: list[InventoryItem], expected_revision: str | None = None):
    """Replace the current inventory atomically, retaining IDs from the draft."""
    with closing(connect()) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            _, revision = snapshot(db)
            if expected_revision is not None and expected_revision != revision:
                raise InventoryConflict()
            db.execute("DELETE FROM inventory_items")
            db.executemany(
                """INSERT INTO inventory_items
                (id, name, container_type, capacity, unit, remaining_quantity, percent, name_unknown)
                VALUES (:id, :name, :container_type, :capacity, :unit, :remaining_quantity, :percent, :name_unknown)""",
                [item.model_dump() for item in items],
            )
            return snapshot(db)[1]


def read_snapshot():
    """Read the rows and their revision from one SQLite snapshot."""
    if not DB_PATH.exists():
        encoded = json.dumps([], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return [], hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        return snapshot(db)


def read_inventory():
    """Open an existing inventory read-only, even when called from chat."""
    return read_snapshot()[0]
