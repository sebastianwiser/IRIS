"""Latest published monthly BLS average prices for a small, explicitly mapped set of foods."""
import math
from datetime import datetime, timezone

import httpx
from agents import function_tool
from pydantic import BaseModel, Field

# Each description and unit refers to a specific BLS national average series.
SERIES = {
    "milk": ("APU0000709112", "Fresh whole milk, fortified", "gallon"),
    "eggs": ("APU0000708111", "Grade A large eggs", "dozen"),
    "bread": ("APU0000702111", "White pan bread", "pound"),
    "butter": ("APU0000FS1101", "Stick butter", "pound"),
    "coffee": ("APU0000717311", "Ground roast coffee", "pound"),
    "bananas": ("APU0000711211", "Bananas", "pound"),
    "rice": ("APU0000701312", "Uncooked long-grain white rice", "pound"),
}
BASE = "https://api.bls.gov/publicAPI/v1/timeseries/data/"


async def latest_price(food: str) -> dict:
    """Get a BLS observation; no key is required for the v1 endpoint."""
    key = food.strip().casefold()
    if key not in SERIES:
        return {"error": "No BLS series mapped for this food.", "available_foods": list(SERIES)}
    series_id, description, unit = SERIES[key]
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(BASE + series_id)
            response.raise_for_status()
            payload = response.json()
        if payload.get("status") != "REQUEST_SUCCEEDED":
            return {"error": "BLS did not accept the request. Try again later."}
        data = payload["Results"]["series"][0]["data"]
        observations = []
        for row in data:
            period = row.get("period", "")
            if len(period) != 3 or not period.startswith("M") or not period[1:].isdigit():
                continue
            month = int(period[1:])
            if not 1 <= month <= 12:
                continue
            try:
                value = float(row["value"])
                year = int(row["year"])
            except (ValueError, TypeError, KeyError):
                continue
            if value >= 0 and math.isfinite(value):
                observations.append((year, month, value))
        if not observations:
            return {"error": "No monthly BLS price was available for this food."}
        year, month, value = max(observations, key=lambda x: (x[0], x[1]))
        return {"food": key, "description": description, "price": value, "currency": "USD",
                "unit": unit, "year": year, "month": month, "geography": "US city average",
                "series_id": series_id, "source": "https://data.bls.gov/timeseries/" + series_id,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "note": "Monthly average, not a current local store quote."}
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return {"error": "BLS data is unavailable. Try again later."}


class BLSLine(BaseModel):
    food: str = Field(min_length=1, max_length=50)
    quantity: float = Field(gt=0, le=10000, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=30)


async def estimate_bls(lines: list[BLSLine]) -> dict:
    if not 1 <= len(lines) <= 20:
        raise ValueError("Provide 1–20 shopping lines.")
    items, missing = [], []
    cache = {}
    for line in lines:
        food = line.food.strip().casefold()
        if food not in cache:
            cache[food] = await latest_price(food)
        quote = cache[food]
        if "error" in quote or line.unit.strip().casefold() != quote.get("unit"):
            missing.append({"food": line.food, "unit": line.unit,
                            "reason": quote.get("error", "Unit does not match the BLS price unit.")})
            continue
        items.append({**quote, "quantity": line.quantity,
                      "estimated_cost": round(quote["price"] * line.quantity, 2)})
    return {"currency": "USD", "items": items, "missing": missing,
            "known_total": round(sum(i["estimated_cost"] for i in items), 2),
            "complete": not missing, "note": "Monthly US averages; excludes taxes and package-size differences."}


@function_tool
async def search_bls_prices(food: str) -> dict:
    """Get the latest available US average BLS price for milk, eggs, bread, butter, coffee, bananas or rice."""
    return await latest_price(food)


@function_tool
async def estimate_bls_grocery_cost(lines: list[BLSLine]) -> dict:
    """Calculate shopping costs with BLS prices. Use exact food keys and price units returned by search."""
    try:
        return await estimate_bls(lines)
    except ValueError as exc:
        return {"error": str(exc)}
