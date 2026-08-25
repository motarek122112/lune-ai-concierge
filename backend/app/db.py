import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from typing import Iterable

from .config import settings

TOKEN_RE = re.compile(r"[A-Za-z0-9\u0600-\u06FF]+", re.UNICODE)

# Small Arabic/English fashion expansions so Arabic customer queries can
# still retrieve English Shopify product descriptions without a local ML model.
QUERY_EXPANSIONS = {
    "بنطلون": ["trouser", "trousers", "pants"],
    "بناطيل": ["trouser", "trousers", "pants"],
    "فستان": ["dress"],
    "فساتين": ["dress", "dresses"],
    "قميص": ["shirt", "top"],
    "بلوزه": ["blouse", "top"],
    "بلوزة": ["blouse", "top"],
    "توب": ["top"],
    "جاكيت": ["jacket", "blazer"],
    "بليزر": ["blazer", "jacket"],
    "جيب": ["skirt"],
    "تنوره": ["skirt"],
    "تنورة": ["skirt"],
    "ساتان": ["satin"],
    "حرير": ["silk"],
    "اسود": ["black"],
    "أسود": ["black"],
    "ابيض": ["white"],
    "أبيض": ["white"],
    "بيج": ["beige"],
    "بني": ["brown"],
    "مقاس": ["size", "sizing"],
    "مقاسات": ["size", "sizes", "sizing"],
    "سعر": ["price"],
    "اسعار": ["price", "prices"],
    "أسعار": ["price", "prices"],
    "متاح": ["available", "availability", "stock"],
    "متوفر": ["available", "availability", "stock"],
    "استرجاع": ["return", "refund"],
    "مرتجع": ["return", "refund"],
    "شحن": ["shipping", "delivery"],
    "توصيل": ["shipping", "delivery"],
    "خصوصيه": ["privacy"],
    "خصوصية": ["privacy"],
    "جديد": ["new", "new arrivals"],
    "الجديد": ["new", "new arrivals"],
    "سهرة": ["evening"],
    "سهره": ["evening"],
}

STOPWORDS = {
    # English
    "a", "an", "the", "and", "or", "of", "to", "for", "in", "on", "with",
    "is", "are", "be", "me", "my", "i", "you", "your", "what", "which", "do",
    "does", "can", "could", "please", "from", "something",
    # Arabic common function words
    "انا", "أنا", "عايز", "عايزة", "عاوزه", "عاوز", "ممكن", "من", "في", "على",
    "علي", "ايه", "إيه", "اي", "أي", "ده", "دي", "هو", "هي", "و", "او", "أو",
    "لي", "ليا", "لو", "عندكم", "عندك",
}

@contextmanager
def connection():
    conn = sqlite3.connect(settings.sqlite_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db() -> None:
    with connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type TEXT NOT NULL,
                source_id TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT,
                text TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                embedding_json TEXT NOT NULL DEFAULT '[]',
                UNIQUE(source_type, source_id, title, text)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_documents_source "
            "ON documents(source_type, source_id)"
        )

def replace_documents(rows: Iterable[dict]) -> int:
    rows = list(rows)
    with connection() as conn:
        conn.execute("DELETE FROM documents")
        conn.executemany(
            """
            INSERT INTO documents
            (source_type, source_id, title, url, text, metadata_json, embedding_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["source_type"],
                    r["source_id"],
                    r["title"],
                    r.get("url"),
                    r["text"],
                    json.dumps(r.get("metadata", {}), ensure_ascii=False),
                    "[]",
                )
                for r in rows
            ],
        )
    return len(rows)

def _tokens(text: str) -> list[str]:
    raw = [t.lower() for t in TOKEN_RE.findall(text or "")]
    expanded: list[str] = []
    for token in raw:
        if token not in STOPWORDS:
            expanded.append(token)
        for extra in QUERY_EXPANSIONS.get(token, []):
            expanded.extend(extra.lower().split())
    return expanded

def _row_to_dict(row, score: float) -> dict:
    return {
        "score": float(score),
        "source_type": row["source_type"],
        "source_id": row["source_id"],
        "title": row["title"],
        "url": row["url"],
        "text": row["text"],
        "metadata": json.loads(row["metadata_json"]),
    }

def search_lexical(query: str, top_k: int = 7) -> list[dict]:
    """
    Lightweight BM25-style retrieval implemented with the Python stdlib only.
    It is intentionally designed for small Shopify catalogs and 512 MB hosts.
    """
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT source_type, source_id, title, url, text, metadata_json
            FROM documents
            """
        ).fetchall()

    if not rows:
        return []

    query_tokens = _tokens(query)

    docs_tokens: list[list[str]] = []
    for row in rows:
        searchable = f"{row['title']} {row['title']} {row['text']}"
        docs_tokens.append(_tokens(searchable))

    # If a query is too generic to retrieve meaningfully, return a useful mix
    # of products/collections instead of arbitrary policy chunks.
    if not query_tokens:
        preferred = sorted(
            rows,
            key=lambda r: (
                0 if r["source_type"] == "product" else
                1 if r["source_type"] == "collection" else 2
            ),
        )
        return [_row_to_dict(r, 0.0) for r in preferred[:top_k]]

    n_docs = len(rows)
    avg_len = sum(len(t) for t in docs_tokens) / max(n_docs, 1)
    df = Counter()
    for tokens in docs_tokens:
        for token in set(tokens):
            df[token] += 1

    k1 = 1.5
    b = 0.75
    scored: list[dict] = []

    for row, tokens in zip(rows, docs_tokens):
        tf = Counter(tokens)
        doc_len = max(len(tokens), 1)
        score = 0.0

        for token in query_tokens:
            freq = tf.get(token, 0)
            if not freq:
                continue
            idf = math.log(1 + (n_docs - df[token] + 0.5) / (df[token] + 0.5))
            denom = freq + k1 * (1 - b + b * doc_len / max(avg_len, 1))
            score += idf * (freq * (k1 + 1)) / denom

        title_lower = row["title"].lower()
        for token in set(query_tokens):
            if token in title_lower:
                score += 1.25

        # Tiny intent priors help keep recommendations and policies relevant.
        qset = set(query_tokens)
        if row["source_type"] == "product" and not (
            {"return", "refund", "privacy", "shipping", "delivery"} & qset
        ):
            score += 0.08
        if row["source_type"] == "policy" and (
            {"return", "refund", "privacy", "shipping", "delivery"} & qset
        ):
            score += 0.6

        scored.append(_row_to_dict(row, score))

    scored.sort(key=lambda x: x["score"], reverse=True)

    # If there was essentially no lexical match, give the LLM a broader,
    # product-first context rather than unrelated policy text.
    if scored and scored[0]["score"] <= 0.10:
        preferred = sorted(
            rows,
            key=lambda r: (
                0 if r["source_type"] == "product" else
                1 if r["source_type"] == "collection" else 2
            ),
        )
        return [_row_to_dict(r, 0.0) for r in preferred[:top_k]]

    return scored[:top_k]

def document_count() -> int:
    with connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
