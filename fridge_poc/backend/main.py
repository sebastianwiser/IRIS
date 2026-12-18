"""Start with: uvicorn backend.main:app --host 127.0.0.1 --port 8001"""
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import PROJECT_DIR
from backend.routes.scans import router as scans_router
from backend.routes.chat import router as chat_router
from backend.routes.inventory import router as inventory_router
from backend.routes.analytics import router as analytics_router

app = FastAPI(title="Fridge scan proof of concept")
app.include_router(scans_router)
app.include_router(chat_router)
app.include_router(inventory_router)
app.include_router(analytics_router)
app.mount("/static", StaticFiles(directory=PROJECT_DIR / "frontend"), name="static")


@app.get("/")
def index():
    return FileResponse(PROJECT_DIR / "frontend" / "index.html")


@app.get("/chat")
def chat():
    return FileResponse(PROJECT_DIR / "frontend" / "chat.html")


@app.get("/analytics")
def analytics():
    return FileResponse(PROJECT_DIR / "frontend" / "analytics.html")


@app.get("/recipes")
@app.get("/analytics/chat")
def specialist_chat():
    return FileResponse(PROJECT_DIR / "frontend" / "chat.html")
