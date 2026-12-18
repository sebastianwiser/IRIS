"""Prepare and apply user-confirmed recipe deductions."""
import sqlite3

from agents import function_tool
from pydantic import BaseModel, Field, model_validator

from backend.proposals import USAGE_KINDS, proposals


class UsageItem(BaseModel):
    item_id: str = Field(min_length=1, max_length=100)
    quantity_used: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=20)


class UsageProposal(BaseModel):
    reason: str = Field(min_length=1, max_length=200)
    changes: list[UsageItem] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_items(self):
        if len({item.item_id for item in self.changes}) != len(self.changes):
            raise ValueError("Each item may appear only once.")
        return self


def create_proposal(proposal: UsageProposal):
    """Save a preview through IRIS; inventory is not changed until a person confirms."""
    return proposals.propose("recipe_usage", proposal)


def confirm_proposal(proposal_id: str):
    """Apply a confirmed deduction once, or reject it if an affected item changed."""
    return proposals.confirm(proposal_id, kinds=USAGE_KINDS)


@function_tool
def propose_recipe_usage(reason: str, changes: list[UsageItem]) -> dict:
    """Prepare a preview of ingredients used. A user must confirm before anything is deducted.

    Use exact item IDs and units from inventory. Ask for clarification if unknown.
    """
    try:
        return create_proposal(UsageProposal(reason=reason, changes=changes))
    except (ValueError, sqlite3.Error) as exc:
        return {"error": str(exc) if isinstance(exc, ValueError) else "Could not create a proposal."}
