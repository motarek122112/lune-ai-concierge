from __future__ import annotations

import os
import logging

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import settings
from .db import init_db, document_count
from .rag import answer, sync_shopify_to_index

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("lune")

app = FastAPI(title="LUNE RAG Concierge API", version="0.2.0")

allow_credentials = "*" not in settings.allowed_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=allow_credentials,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

class HistoryItem(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[HistoryItem] = Field(default_factory=list)
    page_url: str | None = None
    page_title: str | None = None

@app.on_event("startup")
async def startup() -> None:
    init_db()

    auto_sync = os.getenv("AUTO_SYNC_ON_STARTUP", "true").strip().lower() in {
        "1", "true", "yes", "on"
    }

    if auto_sync and document_count() == 0:
        try:
            logger.info("RAG index is empty. Syncing Shopify data on startup...")
            count = await sync_shopify_to_index()
            logger.info("Shopify RAG sync complete: %s documents indexed.", count)
        except Exception:
            logger.exception(
                "Automatic Shopify sync failed. "
                "The API will still start, but chat will return 503 until /api/sync succeeds."
            )

@app.get("/")
def root() -> dict:
    return {"ok": True, "service": "LUNE AI Concierge"}

@app.get("/health")
def health() -> dict:
    return {"ok": True, "documents": document_count()}

@app.post("/api/chat")
def chat(payload: ChatRequest) -> dict:
    if document_count() == 0:
        raise HTTPException(
            status_code=503,
            detail="RAG index is empty. Run POST /api/sync first.",
        )
    try:
        return answer(
            payload.message,
            history=[item.model_dump() for item in payload.history],
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

@app.post("/api/sync")
async def sync(x_sync_secret: str | None = Header(default=None)) -> dict:
    if not settings.sync_secret or x_sync_secret != settings.sync_secret:
        raise HTTPException(status_code=401, detail="Invalid sync secret.")
    try:
        count = await sync_shopify_to_index()
        return {"ok": True, "documents_indexed": count}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
