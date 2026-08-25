import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

def _origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "*")
    return [x.strip() for x in raw.split(",") if x.strip()]

@dataclass(frozen=True)
class Settings:
    # Groq is used for the conversational LLM.
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_chat_model: str = os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-20b")

    # Embeddings run locally, so there is no paid embedding API.
    local_embed_model: str = os.getenv(
        "LOCAL_EMBED_MODEL",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    )

    shopify_store_domain: str = os.getenv("SHOPIFY_STORE_DOMAIN", "")
    shopify_public_store_url: str = os.getenv("SHOPIFY_PUBLIC_STORE_URL", "")
    shopify_client_id: str = os.getenv("SHOPIFY_CLIENT_ID", "")
    shopify_client_secret: str = os.getenv("SHOPIFY_CLIENT_SECRET", "")
    shopify_api_version: str = os.getenv("SHOPIFY_API_VERSION", "2026-07")

    sync_secret: str = os.getenv("SYNC_SECRET", "")
    allowed_origins: tuple[str, ...] = tuple(_origins())
    sqlite_path: str = os.getenv("SQLITE_PATH", "./lune_rag.sqlite3")

settings = Settings()
