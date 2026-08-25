from __future__ import annotations

from functools import lru_cache

from fastembed import TextEmbedding
from openai import OpenAI

from .config import settings
from .db import replace_documents, search_by_embedding
from .shopify import build_source_documents

SYSTEM_INSTRUCTIONS = """
You are LUNE Concierge, the shopping and support assistant for the LUNE fashion store.

Rules:
1. Ground factual store answers in the RETRIEVED STORE CONTEXT supplied to you.
2. Never invent a product, price, size, availability, policy, discount, fabric, or shipping fact.
3. If the context does not contain the answer, say that you don't have that information in the store data yet.
4. For recommendations, explain briefly why the retrieved products fit the request.
5. Be concise, elegant, warm, and premium. Avoid hype.
6. Do not claim an item is in stock unless the context says it is available.
7. Do not provide made-up product URLs.
8. You may answer in Arabic or English, matching the customer's language.
"""

def client() -> OpenAI:
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")
    return OpenAI(
        api_key=settings.groq_api_key,
        base_url="https://api.groq.com/openai/v1",
    )

@lru_cache(maxsize=1)
def embedding_model() -> TextEmbedding:
    return TextEmbedding(model_name=settings.local_embed_model)

def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    vectors = embedding_model().embed(texts)
    return [vector.tolist() for vector in vectors]

def embed_one(text: str) -> list[float]:
    return embed_texts([text])[0]

async def sync_shopify_to_index() -> int:
    docs = await build_source_documents()

    all_embeddings: list[list[float]] = []
    batch_size = 64
    for i in range(0, len(docs), batch_size):
        batch = docs[i:i + batch_size]
        all_embeddings.extend(embed_texts([d["text"] for d in batch]))

    for doc, embedding in zip(docs, all_embeddings):
        doc["embedding"] = embedding

    return replace_documents(docs)

def retrieve(message: str, top_k: int = 7) -> list[dict]:
    return search_by_embedding(embed_one(message), top_k=top_k)

def _context_block(results: list[dict]) -> str:
    parts = []
    for i, r in enumerate(results, 1):
        parts.append(
            f"[SOURCE {i}] type={r['source_type']} title={r['title']} url={r.get('url') or ''}\n"
            f"{r['text']}"
        )
    return "\n\n".join(parts)

def _history_block(history: list[dict]) -> str:
    if not history:
        return ""
    lines = []
    for item in history[-8:]:
        role = "Customer" if item.get("role") == "user" else "LUNE"
        content = str(item.get("content", ""))[:1200]
        lines.append(f"{role}: {content}")
    return "\n".join(lines)

def answer(message: str, history: list[dict] | None = None) -> dict:
    results = retrieve(message)
    context = _context_block(results)
    history_text = _history_block(history or [])

    user_prompt = f"""
RETRIEVED STORE CONTEXT:
{context or "(No relevant indexed store context was found.)"}

RECENT CONVERSATION:
{history_text or "(none)"}

CUSTOMER MESSAGE:
{message}

Answer the customer using the store context. If recommending products, mention only products present above.
""".strip()

    response = client().chat.completions.create(
        model=settings.groq_chat_model,
        messages=[
            {"role": "system", "content": SYSTEM_INSTRUCTIONS.strip()},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=700,
    )

    answer_text = response.choices[0].message.content or ""

    product_cards = []
    seen = set()
    for r in results:
        if r["source_type"] != "product" or r["source_id"] in seen:
            continue
        seen.add(r["source_id"])
        m = r["metadata"]
        product_cards.append({
            "title": r["title"],
            "url": r.get("url"),
            "image": m.get("image"),
            "price": m.get("price"),
            "available": m.get("available"),
        })
        if len(product_cards) >= 3:
            break

    return {
        "answer": answer_text,
        "products": product_cards,
        "sources": [
            {
                "type": r["source_type"],
                "title": r["title"],
                "url": r.get("url"),
                "score": round(r["score"], 4),
            }
            for r in results[:5]
        ],
    }
