"""Read-only calculations against the current inventory snapshot."""
from collections import defaultdict

from agents import function_tool
from backend.database import read_inventory


def summarize_inventory(items: list[dict], threshold: float) -> dict:
    """Compute fullness per record and totals only when units match."""
    low, unknown, totals = [], [], defaultdict(float)
    names = defaultdict(list)
    containers = defaultdict(int)
    fullness = {"empty": 0, "partial": 0, "full": 0, "unknown": 0}
    for item in items:
        quantity, capacity, unit = item["remaining_quantity"], item["capacity"], item["unit"]
        percent = 100 * quantity / capacity if quantity is not None and capacity else item["percent"]
        entry = {"id": item["id"], "name": item["name"], "remaining_quantity": quantity,
                 "capacity": capacity, "unit": unit, "percent_full": round(percent, 2) if percent is not None else None}
        names[item["name"].strip().casefold()].append(entry)
        containers[item.get("container_type") or "Unspecified"] += 1
        if percent is None:
            fullness["unknown"] += 1
        elif percent == 0:
            fullness["empty"] += 1
        elif percent >= 100:
            fullness["full"] += 1
        else:
            fullness["partial"] += 1
        if quantity is not None and unit:
            totals[unit] += quantity
        if percent is None:
            unknown.append(entry)
        elif percent <= threshold:
            low.append(entry)
    duplicates = [group for group in names.values() if len(group) > 1]
    return {
        "total_records": len(items),
        "fullness_overview": fullness,
        "container_breakdown": dict(sorted(containers.items())),
        "threshold_percent": threshold,
        "at_or_below_threshold": low,
        "unknown_fullness": unknown,
        "duplicate_names": duplicates,
        "known_quantities_by_unit": {unit: round(value, 4) for unit, value in totals.items()},
        "caveat": "Amounts may be estimates. Unit totals combine different foods and exclude unknown quantities.",
    }


@function_tool
def inventory_report(threshold_percent: float) -> dict:
    """Calculate current inventory fullness, package counts, duplicate names and quantities by unit.

    threshold_percent is inclusive and must be between 0 and 100.
    """
    if not 0 <= threshold_percent <= 100:
        return {"error": "Threshold must be between 0 and 100."}
    return summarize_inventory(read_inventory(), threshold_percent)
