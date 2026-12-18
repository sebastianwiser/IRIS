"""Read one request-scoped receipt image and offer historical price context."""
from contextvars import ContextVar
from typing import Literal

from agents import function_tool
from pydantic import BaseModel, Field, ValidationError, model_validator

from iris.llm import parse_json

from backend import config
from backend.adapters import astra
from backend.tools.prices import find_prices

receipt_image = ContextVar("receipt_image", default=None)
receipt_result = ContextVar("receipt_result", default=None)


class ReceiptLine(BaseModel):
    receipt_text: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=150)
    count: int = Field(ge=1, le=30)
    line_price: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)
    container_type: str | None = Field(default=None, max_length=25)
    capacity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Literal["mg", "g", "kg", "mL", "L", "oz", "fl_oz", "lb", "item"] | None = None
    size_source: Literal["receipt", "estimated", "unknown"]
    identification_status: Literal["identified", "possible", "unidentified"] = "possible"
    reason: str = Field(max_length=300)

    @model_validator(mode="after")
    def valid_size(self):
        if (self.capacity is None) != (self.unit is None):
            raise ValueError("Size and unit must be provided together.")
        if self.size_source in ("receipt", "estimated") and self.capacity is None:
            raise ValueError("Receipt size is missing.")
        if self.size_source == "unknown" and self.capacity is not None:
            raise ValueError("Unknown size must not have a capacity.")
        if self.unit == "item" and self.capacity is not None and not self.capacity.is_integer():
            raise ValueError("Package counts must be whole.")
        return self


class ReceiptResult(BaseModel):
    items: list[ReceiptLine] = Field(max_length=100)


async def analyze_receipt(data: bytes) -> dict:
    prompt = (config.PROJECT_DIR / "prompts" / "receipt.txt").read_text(encoding="utf-8")
    raw, usage = await astra.analyze_image(data, prompt)
    result = ReceiptResult.model_validate(parse_json(raw))
    lines = []
    for item in result.items:
        row = item.model_dump()
        # Only exact-name matches are returned. Old national averages are context,
        # never proof of a brand, package size or current local price.
        try:
            matches = find_prices(item.name).get("matches", [])
            row["price_references"] = [
                {k: match[k] for k in ("name", "form", "price", "price_unit", "year", "source")}
                for match in matches if match["name"].casefold() == item.name.casefold()
            ][:3]
        except Exception:
            row["price_references"] = []
        row["price_check"] = None
        # Compare only a clear fresh/frozen/canned match priced per pound.
        # This is context for a human, never a way to assert an exact package.
        text = (item.receipt_text + " " + item.name).casefold()
        forms = [form for form in ("fresh", "frozen", "canned") if form in text]
        if item.line_price is not None and item.capacity is not None and item.unit in ("lb", "oz") and len(forms) == 1:
            reference = next((r for r in row["price_references"]
                              if r["form"].casefold() == forms[0] and r["price_unit"].casefold() == "per pound"), None)
            if reference:
                pounds = item.capacity if item.unit == "lb" else item.capacity / 16
                benchmark = pounds * reference["price"]
                if benchmark > 0:
                    actual = item.line_price / item.count
                    row["price_check"] = {
                        "receipt_price_per_package": round(actual, 2),
                        "historical_benchmark_per_package": round(benchmark, 2),
                        "note": "2023 national average, not a store or exact-product match. Discounts and geography can change prices."
                    }
        lines.append(row)
    return {"items": lines, "model": config.MODEL, "usage": usage,
            "price_note": "USDA references are 2023 national averages, not exact product matches or current store prices."}


@function_tool
async def inspect_receipt() -> dict:
    """Read the receipt photo attached to this message and find purchased food."""
    data = receipt_image.get()
    if data is None:
        return {"error": "No receipt image was attached to this message."}
    cache = receipt_result.get()
    if cache and cache.get("data") is not None:
        return cache["data"]
    try:
        result = await analyze_receipt(data)
        if cache is not None:
            cache["data"] = result
        return result
    except (ValueError, ValidationError):
        return {"error": "Could not interpret this receipt. Try a clearer photo."}
