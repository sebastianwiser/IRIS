"""Validate inputs at the application boundary."""
from typing import Literal
from pydantic import BaseModel, Field, model_validator


class Finder(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    lift_ticket: str = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def no_blank_values(self):
        if any(not v.strip() for v in self.model_dump().values()) or '@' not in self.email:
            raise ValueError('Enter all pickup details and a valid email address.')
        return self


ItemType = Literal['ski', 'snowboard', 'poles']


class IntakeItem(BaseModel):
    """Gear being logged. Anything scanned in is being held, so it is always saved as lost."""
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=1000)
    item_type: ItemType

    @model_validator(mode='after')
    def validate_item(self):
        if not self.name.strip() or not self.description.strip():
            raise ValueError('Name and description are required.')
        return self


class ScanItems(BaseModel):
    items: list[IntakeItem] = Field(min_length=1, max_length=50)


class Confirmation(BaseModel):
    finder: Finder | None = None


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict] = Field(default_factory=list, max_length=20)
