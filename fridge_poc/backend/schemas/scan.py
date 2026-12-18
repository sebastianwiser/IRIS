"""The application contract, independent of the provider's response format."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class SectionItem(BaseModel):
    """Only send the selected section's hints, never the whole inventory."""
    number: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=200)
    status: Literal["identified", "possible", "unidentified", "confirmed"]
    container: str | None = Field(default=None, max_length=25)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class ModelDetection(BaseModel):
    name: str = Field(min_length=1)
    identification_status: Literal["identified", "possible", "unidentified"]
    uncertainty_reason: str | None
    box: tuple[float, float, float, float]
    match_number: int | None = None  # Only a suggestion pointing to an original box.

    # Package size and fill level are independent proposals. Zero means empty.
    container_type: Literal[
        "bottle", "jar", "carton", "can", "bag", "box", "tub", "tray",
        "pouch", "wrapper", "container", "other",
    ] | None = None
    capacity: float | None = Field(default=None, gt=0, strict=True, allow_inf_nan=False)
    unit: Literal["mg", "g", "kg", "mL", "L", "oz", "fl_oz", "lb", "item"] | None = None
    capacity_source: Literal["label", "estimated", "unknown", "not_applicable"] = "unknown"
    fullness_percent: float | None = Field(default=None, ge=0, le=100, strict=True, allow_inf_nan=False)
    fullness_source: Literal["estimated", "assumed"] | None = None

    @field_validator("match_number", mode="before")
    @classmethod
    def valid_hint(cls, value):
        # An unusable suggestion should never discard the close-up or link a box.
        return value if type(value) is int and value > 0 else None

    @model_validator(mode="after")
    def valid_package(self):
        if self.capacity_source == "not_applicable":
            if self.fullness_percent is not None or self.fullness_source is not None:
                raise ValueError("Loose items are counted, not measured by fullness")
            if self.container_type is not None or self.capacity is not None or self.unit != "item":
                raise ValueError("Loose items use item units and have no package")
        elif self.capacity_source == "unknown":
            if self.capacity is not None or self.unit is not None:
                raise ValueError("An unknown size has no capacity or unit")
        elif self.capacity is None or self.unit is None:
            raise ValueError("A package size requires both a capacity and a unit")
        elif self.unit == "item" and not self.capacity.is_integer():
            raise ValueError("Package counts must be whole numbers")
        return self

    @model_validator(mode="after")
    def valid_box(self):
        left, top, right, bottom = self.box
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise ValueError("Box coordinates must be ordered and between 0 and 1")
        return self


class ModelResult(BaseModel):
    items: list[ModelDetection]


class Detection(ModelDetection):
    detection_id: str
    # Only the app can mark a size as a local fallback.
    size_defaulted: bool = False


class ImageInfo(BaseModel):
    width: int
    height: int
    data_url: str  # The exact normalized image that was sent to the model.


class Usage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None


class ScanResult(BaseModel):
    scan_id: str
    model: str
    prompt_version: str
    image: ImageInfo
    detections: list[Detection]
    api_seconds: float
    usage: Usage
