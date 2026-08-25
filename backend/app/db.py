import json
import sqlite3
from contextlib import contextmanager
from typing import Iterable
import numpy as np

from .config import settings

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
                embedding_json TEXT NOT NULL,
                UNIQUE(source_type, source_id, title, text)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_source ON documents(source_type, source_id)")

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
                    json.dumps(r["embedding"]),
                )
                for r in rows
            ],
        )
    return len(rows)

def search_by_embedding(query_embedding: list[float], top_k: int = 6) -> list[dict]:
    q = np.asarray(query_embedding, dtype=np.float32)
    q_norm = np.linalg.norm(q)
    if q_norm == 0:
        return []

    with connection() as conn:
        rows = conn.execute(
            "SELECT source_type, source_id, title, url, text, metadata_json, embedding_json FROM documents"
        ).fetchall()

    scored = []
    for row in rows:
        v = np.asarray(json.loads(row["embedding_json"]), dtype=np.float32)
        denom = np.linalg.norm(v) * q_norm
        score = float(np.dot(v, q) / denom) if denom else 0.0
        scored.append(
            {
                "score": score,
                "source_type": row["source_type"],
                "source_id": row["source_id"],
                "title": row["title"],
                "url": row["url"],
                "text": row["text"],
                "metadata": json.loads(row["metadata_json"]),
            }
        )

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]

def document_count() -> int:
    with connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
