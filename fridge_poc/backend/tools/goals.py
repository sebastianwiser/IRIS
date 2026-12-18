"""Arithmetic for user-supplied nutrition goals."""
from agents import function_tool


@function_tool
def calculate_calorie_goal(daily_calories: float, days: int) -> dict:
    """Multiply the user's stated daily calorie goal by a number of days."""
    if not 0 < daily_calories <= 20000 or not 1 <= days <= 366:
        return {"error": "Use a positive daily target up to 20,000 and 1–366 days."}
    return {"daily_kcal": daily_calories, "days": days,
            "total_kcal": round(daily_calories * days, 2),
            "note": "Arithmetic for a user-provided target, not a recommended intake."}
