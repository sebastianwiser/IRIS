"""Local FastAPI application. Start it from the repository root."""
from contextlib import asynccontextmanager
from pathlib import Path
import logging
import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from . import agent, config, database, vision
from .models import Chat, Confirmation, ScanItems

logging.getLogger('httpx').setLevel(logging.WARNING)

@asynccontextmanager
async def lifespan(app):
    database.initialize()
    yield

app = FastAPI(title='Ski Lost & Found POC', lifespan=lifespan)
app.mount('/static', StaticFiles(directory=config.PROJECT / 'frontend'), name='static')

@app.get('/')
def index():
    return FileResponse(config.PROJECT / 'frontend' / 'index.html')

@app.get('/api/inventory')
def inventory():
    return {'items': database.list_private()}

@app.post('/api/scan')
async def scan(file: UploadFile = File(...)):
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, 'Image must be under 10 MB.')
    try:
        return await vision.scan(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, 'Image scan failed. Check your OpenAI access and try again.') from exc

@app.get('/api/skis/{ski_id}/history')
def ski_history(ski_id: str):
    return {'events': database.history(ski_id)}

@app.post('/api/inventory')
def save_initial(body: ScanItems):
    database.add_initial([item.model_dump() for item in body.items])
    return {'status': 'saved', 'count': len(body.items)}

@app.post('/api/chat')
async def chat(body: Chat):
    try:
        return await agent.chat(body.message, body.history)
    except Exception:
        logging.exception('Ski agent request failed')
        raise HTTPException(502, 'The agent could not respond. Check your OpenAI access and try again.')

@app.post('/api/proposals/{proposal_id}/confirm')
def confirm(proposal_id: str, body: Confirmation):
    try:
        return database.confirm_proposal(proposal_id, body.finder.model_dump() if body.finder else None)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
