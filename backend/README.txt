LUNE Low-Memory RAG Patch

Why:
Render 512 MB was running out of memory while loading ONNX embedding models.

What this patch does:
- Removes FastEmbed / ONNX / local embedding models entirely.
- Uses a tiny BM25-style lexical retriever written with Python stdlib.
- Keeps Groq as the answer-generation LLM.
- Keeps Shopify sync and product cards.
- Includes a few Arabic-to-English fashion query expansions.
- Requires no paid embedding API and uses much less RAM.

Copy into backend:
- app/db.py
- app/rag.py
- requirements.txt
- render.yaml (optional source config)

Then commit/push.

Render Build Command MUST be:
pip install -r requirements.txt

Render Start Command:
uvicorn app.main:app --host 0.0.0.0 --port $PORT

The old LOCAL_EMBED_MODEL environment variable can be deleted or left there; this patch ignores it.
