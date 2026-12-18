"""Chat can write its own history. Inventory access here is read-only."""
import sqlite3
import asyncio
import json
from typing import Literal

import httpx
from openai import APIError
from agents import AgentsException, MaxTurnsExceeded
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from backend.agents.activity import activity_sink
from backend.tools.receipt import receipt_image
from backend.services.scan_service import prepare_image, InvalidImage
from backend import config
from pydantic import BaseModel, ConfigDict, Field

from backend import chat_database as chats
from backend.database import read_inventory
from backend.services import chat_service

router = APIRouter()
NOT_FOUND = "This chat no longer exists."


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    chat_id: int | None = Field(default=None, gt=0)
    agent: Literal["coordinator", "analytics", "recipe"] = "coordinator"


@router.get("/api/chats")
def list_chats():
    return {"chats": chats.list_chats()}


@router.get("/api/chats/{chat_id}")
def get_chat(chat_id: int):
    chat = chats.get_chat(chat_id)
    if chat is None:
        raise HTTPException(404, NOT_FOUND)
    return chat


@router.delete("/api/chats/{chat_id}/messages")
def clear_chat(chat_id: int):
    if not chats.clear_chat(chat_id):
        raise HTTPException(404, NOT_FOUND)
    return {"cleared": True}


@router.delete("/api/chats/{chat_id}")
def delete_chat(chat_id: int):
    if not chats.delete_chat(chat_id):
        raise HTTPException(404, NOT_FOUND)
    return {"deleted": True}


@router.post("/api/chat")
async def chat(request: ChatRequest):
    # The browser sends a question and one optional ID, never stock, history or SQL.
    try:
        rows = read_inventory()
        if not rows:
            raise HTTPException(409, "Finish setup before asking a question.")
        current = get_chat(request.chat_id) if request.chat_id else {"turns": [], "revision": 0}
        # Activity is for the user, not conversation context for the model.
        history = [{"question": turn["question"], "answer": turn["answer"]} for turn in current["turns"]]
        answer, activity = await chat_service.answer_question(rows, history, request.question, request.agent)
        chat_id = chats.save_turn(request.chat_id, current["revision"], request.question, answer, activity)
    except sqlite3.Error as exc:
        raise HTTPException(500, "Could not access the local database.") from exc
    except chat_service.InputTooLarge as exc:
        raise HTTPException(413, "The inventory and question exceed the chat input limit.") from exc
    except MaxTurnsExceeded as exc:
        raise HTTPException(502, "This request needed too many steps. Try asking about a smaller group of items.") from exc
    except (httpx.HTTPError, APIError, AgentsException, ValueError) as exc:
        raise HTTPException(502, "Couldn’t get an answer. Check your OpenAI access and try again.") from exc

    if chat_id is None:
        raise HTTPException(409, "This chat changed while you were waiting. Reload to continue.")
    return {"chat_id": chat_id, "answer": answer, "activity": activity}


async def stream_chat(request: ChatRequest, image: bytes | None = None):
    """Send observed events as they happen and the saved answer at the end."""
    async def generate():
        queue = asyncio.Queue()
        async def run():
            token = activity_sink.set(lambda events: queue.put_nowait({"type": "activity", "activity": events}))
            image_token = receipt_image.set(image)
            try:
                queue.put_nowait({"type": "status", "message": "Preparing your request…"})
                result = await chat(request)
                queue.put_nowait({"type": "answer", **result})
            except HTTPException as exc:
                queue.put_nowait({"type": "error", "message": exc.detail})
            except Exception:
                queue.put_nowait({"type": "error", "message": "The request could not be completed."})
            finally:
                receipt_image.reset(image_token)
                activity_sink.reset(token)
                queue.put_nowait(None)
        task = asyncio.create_task(run())
        try:
            while (message := await queue.get()) is not None:
                yield json.dumps(message, ensure_ascii=False) + "\n"
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return StreamingResponse(generate(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/chat/stream")
async def normal_stream(request: ChatRequest):
    return await stream_chat(request)


@router.post("/api/chat/receipt")
async def receipt_chat(file: UploadFile = File(...), question: str = Form(..., min_length=1, max_length=2000),
                       chat_id: int | None = Form(default=None)):
    """Attach one image to a coordinator turn without storing the photo."""
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    await file.close()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Choose a receipt photo smaller than 10 MB.")
    try:
        image, _ = prepare_image(data)
        request = ChatRequest(question=question, chat_id=chat_id, agent="coordinator")
    except InvalidImage as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, "Enter a valid message and receipt.") from exc
    return await stream_chat(request, image)
