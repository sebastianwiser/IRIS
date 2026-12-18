"""The reviewed values the app can save as inventory."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class InventoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    container_type: str | None = Field(default=None, max_length=25)
    capacity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Literal["mg", "g", "kg", "mL", "L", "oz", "fl_oz", "lb", "item"] | None = None
    remaining_quantity: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    percent: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    name_unknown: bool = False

    @model_validator(mode="after")
    def valid_amounts(self):
        if self.remaining_quantity is not None and self.unit is None:
            raise ValueError("A remaining quantity needs a unit")
        if self.capacity is not None and self.unit is None:
            raise ValueError("A capacity needs a unit")
        if self.capacity is not None and self.remaining_quantity is not None and self.remaining_quantity > self.capacity:
            raise ValueError("Remaining quantity cannot exceed capacity")
        return self


class Inventory(BaseModel):
    items: list[InventoryItem] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Item IDs must be unique")
        return self
