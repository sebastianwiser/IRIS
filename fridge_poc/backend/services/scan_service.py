"""Prepare one photo, call Astra, and turn its answer into app data."""
import base64
import json
import re
import time
import uuid

from iris import image as iris_image
from iris.image import InvalidImage  # noqa: F401  (routes catch scan_service.InvalidImage)
from iris.llm import parse_json
from pydantic import ValidationError

from backend import config
from backend.adapters import astra
from backend.schemas.scan import Detection, ImageInfo, ModelResult, ScanResult, SectionItem, Usage


class InvalidModelResponse(Exception):
    """The model's response cannot safely be displayed as detections."""


def prepare_image(data: bytes) -> tuple[bytes, tuple[int, int]]:
    """One oriented JPEG for both the model and the browser, with the fridge's size limit."""
    return iris_image.prepare_image(data, max_pixels=config.MAX_IMAGE_PIXELS)


def parse_detections(text: str) -> list[Detection]:
    """Validate all detections; don't silently discard bad boxes or fields."""
    try:
        model_result = ModelResult.model_validate(parse_json(text))
    except (ValueError, ValidationError, TypeError) as exc:
        raise InvalidModelResponse("The model returned an invalid item list.") from exc
    return [Detection(detection_id=str(uuid.uuid4()), **item.model_dump()) for item in model_result.items]


def complete_estimates(item: Detection) -> None:
    """Fill gaps after validation without paying for another scan."""
    if item.capacity_source == "not_applicable":
        return  # Each loose item already represents one unit.

    eggs = item.name.lower() in {"eggs", "chicken eggs"}
    drink = re.search(r"\b(milk|juice|water)$", item.name, re.IGNORECASE)
    item.container_type = item.container_type or ("carton" if eggs or drink else "container")
    if item.capacity is None:
        # Editable starting sizes only. Never label these as measurements.
        sizes = {"bottle": (500, "mL"), "carton": (1, "L"), "jar": (350, "g"),
                 "can": (355, "mL"), "tray": (500, "g"), "pouch": (100, "g")}
        if eggs:
            item.capacity, item.unit = 12, "item"
        elif drink:
            item.capacity, item.unit = 1, "L"
        else:
            item.capacity, item.unit = sizes.get(item.container_type, (250, "g"))
        item.capacity_source = "estimated"
        item.size_defaulted = True

    if item.fullness_percent is None:
        item.fullness_percent = 50
        item.fullness_source = "assumed"
    elif item.fullness_source is None:
        item.fullness_source = "assumed"


async def scan_photo(data: bytes, section: list[SectionItem] | None = None) -> ScanResult:
    """The full scan workflow, separate from HTTP and frontend concerns."""
    image, (width, height) = prepare_image(data)
    prompt = config.PROMPT_PATH.read_text(encoding="utf-8")
    version = config.PROMPT_VERSION
    # An empty list is a close-up of an area the first pass missed.
    if section is not None:
        prompt += "\n" + config.RETAKE_PATH.read_text(encoding="utf-8")
        prompt += "\n" + json.dumps([item.model_dump() for item in section])
        version = config.RETAKE_VERSION
    start = time.monotonic()
    text, usage = await astra.analyze_image(image, prompt)
    api_seconds = round(time.monotonic() - start, 2)
    detections = parse_detections(text)
    # Conflicting suggestions stay unassigned for manual comparison.
    numbers = {item.number for item in section or []}
    proposed = [item.match_number for item in detections]
    for item in detections:
        if item.match_number not in numbers or proposed.count(item.match_number) != 1:
            item.match_number = None
        complete_estimates(item)
    return ScanResult(
        scan_id=str(uuid.uuid4()), model=config.MODEL, prompt_version=version,
        image=ImageInfo(width=width, height=height, data_url="data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")),
        detections=detections, api_seconds=api_seconds,
        usage=Usage(input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens")),
    )
