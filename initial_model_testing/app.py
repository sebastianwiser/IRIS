import asyncio
import hashlib
import io
import json
import math
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel

from providers import anthropic_client, google_client, openai_client

BASE = Path(__file__).resolve().parent
load_dotenv(BASE.parent / ".env")
PHOTOS = BASE / "photos"
RESULTS = BASE / "results"
REVIEWS = BASE / "reviews"
PROVIDERS = {"OpenAI": openai_client, "Anthropic": anthropic_client, "Google": google_client}
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
runs = {}
app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


class ScanRequest(BaseModel):
    photo: str


class ReviewRequest(BaseModel):
    detections: dict
    missed: list
    elapsed_seconds: float
    finished: bool


def photo_path(name):
    path = PHOTOS / name
    if Path(name).name != name or path.suffix.lower() not in EXTENSIONS or not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Photo not found")
    return path


def image_bytes(name):
    with Image.open(photo_path(name)) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=95)
        return buffer.getvalue(), image.size


def validate(text):
    # Accept a single Markdown code block while preserving the original response.
    fenced = re.fullmatch(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*", text or "", re.DOTALL | re.IGNORECASE)
    candidate = fenced.group(1) if fenced else text
    try:
        value = json.loads(candidate)
    except (ValueError, TypeError):
        return None, ["Response is not valid JSON."]
    if not isinstance(value, dict) or not isinstance(value.get("items"), list):
        return value, ["Response must be an object with an items array."]
    errors = []
    for index, item in enumerate(value["items"], 1):
        if not isinstance(item, dict):
            errors.append(f"Item {index} must be an object.")
            continue
        if not isinstance(item.get("name"), str) or not item["name"].strip():
            errors.append(f"Item {index}: name must be a non-empty string.")
        if not isinstance(item.get("identified"), bool):
            errors.append(f"Item {index}: identified must be a boolean.")
        if not isinstance(item.get("amount"), str):
            errors.append(f"Item {index}: amount must be a string.")
        box = item.get("box")
        if not (isinstance(box, list) and len(box) == 4 and
                all(type(v) in (int, float) and math.isfinite(v) for v in box) and
                0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            errors.append(f"Item {index}: box must be [left, top, right, bottom] with ordered coordinates from 0 to 1.")
    return value, errors


def restore_run(run_id):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        return None
    directory = RESULTS / run_id
    providers = {}
    for name in PROVIDERS:
        path = directory / f"{name.lower()}.json"
        if not path.is_file():
            return None
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("response_text") is not None:
            parsed, errors = validate(result["response_text"])
            result.update(parsed_response=parsed, validation_errors=errors, status="invalid" if errors else "success")
        providers[name] = result
    return {"run_id": run_id, "photo": providers["OpenAI"]["photo"], "complete": True, "providers": providers}


def save_result(run_id, provider, result):
    directory = RESULTS / run_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{provider.lower()}.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")


async def scan_provider(run_id, name, adapter, image, prompt, metadata):
    started = time.monotonic()
    result = {**metadata, "provider": name, "model": adapter.MODEL, "status": "error",
              "raw_response": None, "response_text": None, "parsed_response": None,
              "validation_errors": [], "usage": None}
    try:
        async with httpx.AsyncClient(timeout=180, follow_redirects=False) as client:
            raw, text, usage = await adapter.scan(client, image, prompt)
        result.update(raw_response=raw, response_text=text, usage=usage)
        parsed, errors = validate(text)
        result.update(parsed_response=parsed, validation_errors=errors,
                      status="invalid" if errors else "success")
    except httpx.HTTPStatusError as exc:
        result["error"] = f"Provider returned HTTP {exc.response.status_code}. Check API access and billing."
        try:
            result["raw_response"] = exc.response.json()
        except ValueError:
            result["raw_response"] = exc.response.text
    except httpx.TimeoutException:
        result["error"] = "Provider request timed out after 180 seconds."
    except httpx.RequestError:
        result["error"] = "Could not connect to provider. Check your network connection."
    except Exception as exc:
        result["error"] = str(exc) if isinstance(exc, ValueError) else f"Unexpected {type(exc).__name__} while processing response."
    result["response_seconds"] = round(time.monotonic() - started, 2)
    try:
        save_result(run_id, name, result)
    except OSError:
        result["save_error"] = "Could not save result to disk."
    runs[run_id]["providers"][name] = result


async def run_scan(run_id, image, prompt, metadata):
    await asyncio.gather(*(scan_provider(run_id, name, adapter, image, prompt, metadata)
                           for name, adapter in PROVIDERS.items()))
    runs[run_id]["complete"] = True


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/api/photos")
def photos():
    return sorted(p.name for p in PHOTOS.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in EXTENSIONS)


@app.get("/api/photos/{name}")
def photo(name: str):
    data, _ = image_bytes(name)
    return Response(data, media_type="image/jpeg")


@app.post("/api/scans")
async def start_scan(request: ScanRequest):
    image, size = image_bytes(request.photo)
    prompt = (BASE / "prompt.txt").read_text(encoding="utf-8")
    run_id = uuid.uuid4().hex
    metadata = {"run_id": run_id, "photo": request.photo,
                "original_photo_sha256": hashlib.sha256(photo_path(request.photo).read_bytes()).hexdigest(),
                "sent_image_sha256": hashlib.sha256(image).hexdigest(), "image_size": list(size),
                "prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "started_at": datetime.now(timezone.utc).isoformat(),
                "settings": {"image": "EXIF-normalized JPEG, quality 95", "timeout_seconds": 180,
                             "provider_defaults": True, "anthropic_max_tokens": 8192}}
    runs[run_id] = {"run_id": run_id, "photo": request.photo, "complete": False,
                    "providers": {name: {"status": "running", "model": adapter.MODEL} for name, adapter in PROVIDERS.items()}}
    asyncio.create_task(run_scan(run_id, image, prompt, metadata))
    return {"run_id": run_id}


@app.get("/api/latest-scan")
def latest_scan():
    if RESULTS.exists():
        directories = sorted((p for p in RESULTS.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
        for directory in directories:
            if restore_run(directory.name) is not None:
                return {"run_id": directory.name}
    raise HTTPException(404, "No completed saved scans found")


@app.get("/api/scans/{run_id}")
def scan_status(run_id: str):
    if run_id not in runs:
        restored = restore_run(run_id)
        if restored is None:
            raise HTTPException(404, "Scan not found or incomplete; in-progress scans do not survive a server restart.")
        runs[run_id] = restored
    return runs[run_id]


@app.get("/api/scans/{run_id}/reviews")
def get_reviews(run_id: str):
    scan_status(run_id)
    result = {}
    for name in PROVIDERS:
        path = REVIEWS / run_id / f"{name.lower()}.json"
        if path.is_file():
            result[name] = json.loads(path.read_text(encoding="utf-8"))
    return result


@app.put("/api/scans/{run_id}/reviews/{provider}")
def save_review(run_id: str, provider: str, review: ReviewRequest):
    if run_id not in runs or provider not in PROVIDERS:
        raise HTTPException(404, "Scan or provider not found")
    if runs[run_id]["providers"][provider]["status"] == "running":
        raise HTTPException(409, "Wait for the model response before reviewing")
    directory = REVIEWS / run_id
    directory.mkdir(parents=True, exist_ok=True)
    record = {"run_id": run_id, "provider": provider, "photo": runs[run_id]["photo"],
              "saved_at": datetime.now(timezone.utc).isoformat(), **review.model_dump()}
    (directory / f"{provider.lower()}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"saved": True}
