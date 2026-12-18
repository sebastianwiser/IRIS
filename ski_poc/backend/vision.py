"""One photo and one vision call, using the shared IRIS image preparation and model call."""
import os

from typing import Literal

from pydantic import BaseModel, Field
from iris import llm
from iris.image import prepare_image
from . import config


class Detection(BaseModel):
    item_type: Literal['ski', 'snowboard', 'poles']
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=1000)


class Detections(BaseModel):
    items: list[Detection] = Field(max_length=50)


async def _post(path, payload, timeout):
    return await llm.post(path, payload, timeout, key=os.getenv('OPENAI_API_KEY', ''))


async def scan(data):
    """Return suggested gear records for review. Saved records are always logged as lost."""
    image, _ = prepare_image(data)
    prompt = (config.PROJECT / 'prompts' / 'initial_scan.txt').read_text(encoding='utf-8')
    text, _usage = await llm.respond(model=config.VISION_MODEL, timeout=180,
                                     input_data=llm.image_input(prompt, image), send=_post)
    try:
        return Detections.model_validate(llm.parse_json(text)).model_dump()
    except (ValueError, TypeError) as exc:
        raise ValueError('The model returned an invalid gear list. Try scanning again.') from exc
