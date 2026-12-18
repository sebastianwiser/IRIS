"""USDA historical price catalog. This database is separate from inventory."""
import csv
import sqlite3
from contextlib import closing
from pathlib import Path

from agents import function_tool
from pydantic import BaseModel, Field

from backend.config import PROJECT_DIR

PRICE_DB = PROJECT_DIR / "data" / "food_prices.db"
SOURCE = "https://www.ers.usda.gov/data-products/fruit-and-vegetable-prices"
DATA_DIR = PROJECT_DIR / "data_sources"


def ensure_catalog():
    """Create the local catalog on first use, preserving USDA's data and units."""
    PRICE_DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(PRICE_DB)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS prices (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, form TEXT NOT NULL,
            price REAL NOT NULL, price_unit TEXT NOT NULL, year INTEGER NOT NULL,
            geography TEXT NOT NULL, source TEXT NOT NULL
        )""")
        # Serialize first-time imports when multiple tool calls arrive together.
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT count(*) FROM prices").fetchone()[0]:
            return
        for filename, column in (("usda_fruit_2023.csv", "Fruit"),
                                 ("usda_vegetables_2023.csv", "Vegetable")):
            with (DATA_DIR / filename).open(encoding="utf-8-sig", newline="") as file:
                for row in csv.DictReader(file):
                    try:
                        price = float(row["AverageRetailPrice"])
                        if price <= 0:
                            continue
                        db.execute("""INSERT INTO prices(name,form,price,price_unit,year,geography,source)
                                      VALUES(?,?,?,?,?,?,?)""",
                                   (row[column], row["Form"], price,
                                    row["AverageRetailPriceUnitOfMeasure"],
                                    2023, "US national average", SOURCE))
                    except (ValueError, KeyError):
                        continue


def find_prices(query: str):
    if not query.strip() or len(query) > 120:
        return {"error": "Enter a food name of at most 120 characters."}
    ensure_catalog()
    with closing(sqlite3.connect(PRICE_DB.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT * FROM prices WHERE instr(lower(name), lower(?)) > 0 ORDER BY name,form LIMIT 20",
            (query.strip(),),
        )
        return {"matches": [dict(row) for row in rows],
                "note": "2023 national averages, not current or local store prices. Select the correct food and form."}


@function_tool
def search_food_prices(query: str) -> dict:
    """Search USDA 2023 US national average fruit and vegetable prices by food name."""
    return find_prices(query)


class ShoppingLine(BaseModel):
    price_id: int = Field(gt=0)
    quantity: float = Field(gt=0, le=10000, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=120)


def estimate_shopping(lines: list[ShoppingLine]):
    """Multiply compatible quantities by historical prices. Never convert units."""
    if not 1 <= len(lines) <= 50:
        raise ValueError("Provide 1–50 shopping lines.")
    ensure_catalog()
    output, missing = [], []
    with closing(sqlite3.connect(PRICE_DB.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for line in lines:
            row = db.execute("SELECT * FROM prices WHERE id = ?", (line.price_id,)).fetchone()
            if row is None or row["price_unit"].casefold().strip() != ("per " + line.unit.casefold().strip()):
                missing.append({"price_id": line.price_id, "unit": line.unit,
                                "reason": "Price missing or units do not match exactly."})
                continue
            output.append({**dict(row), "quantity": line.quantity, "estimated_cost": round(row["price"] * line.quantity, 2)})
    return {"currency": "USD", "items": output, "missing": missing,
            "known_total": round(sum(i["estimated_cost"] for i in output), 2),
            "complete": not missing,
            "note": "Historical 2023 national averages, not a current store quote. Excludes taxes and packaging."}


@function_tool
def estimate_grocery_cost(lines: list[ShoppingLine]) -> dict:
    """Estimate cost of items using catalog price IDs and exact units, such as pound."""
    try:
        return estimate_shopping(lines)
    except ValueError as exc:
        return {"error": str(exc)}
