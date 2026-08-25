from __future__ import annotations

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import settings
from .db import init_db, document_count
from .rag import answer, sync_shopify_to_index

app = FastAPI(title="LUNE RAG Concierge API", version="0.1.0")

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
def startup() -> None:
    init_db()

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
