"""HTTP input and error handling for the scan workflow."""
import logging

import httpx
from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError

from backend import config
from backend.schemas.scan import SectionItem
from backend.services import scan_service

router = APIRouter()
section_items = TypeAdapter(list[SectionItem])
log = logging.getLogger(__name__)


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@router.post("/api/scans")
async def scan(file: UploadFile = File(...), section: str | None = Form(None, max_length=64000)):
    # Reading one byte past the limit lets us reject large uploads without keeping them all in memory.
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    await file.close()
    if len(data) > config.MAX_UPLOAD_BYTES:
        return error(413, "image_too_large", "Choose an image smaller than 10 MB.")
    try:
        context = None if section is None else section_items.validate_json(section)
    except ValidationError:
        return error(400, "invalid_section", "Select the section again before scanning.")
    if context and (len(context) > 100 or len({item.number for item in context}) != len(context)):
        return error(400, "invalid_section", "Choose a smaller section with distinct items.")
    try:
        return await scan_service.scan_photo(data, context)
    except scan_service.InvalidImage as exc:
        return error(400, "invalid_image", str(exc))
    except scan_service.InvalidModelResponse:
        log.warning("The model returned an invalid detection list")
        return error(502, "invalid_model_response", "The model returned an invalid result. Please try again.")
    except (httpx.HTTPError, ValueError):
        # Provider errors can contain sensitive details; keep them out of the browser and logs.
        log.warning("Astra request failed; check API access and configuration")
        return error(502, "scan_failed", "The scan could not be completed. Check your API access and try again.")
