# LUNE AI Concierge — RAG Starter

This is an end-to-end starter for a Shopify RAG shopping concierge.

## What it already does

- Floating LUNE-styled chat widget
- Shopify products + collections ingestion
- Shopify legal policies ingestion when `read_legal_policies` is granted
- OpenAI embeddings (`text-embedding-3-small` by default)
- Local SQLite vector store + cosine similarity
- Grounded answers through the OpenAI Responses API
- Product cards returned under relevant answers
- Arabic/English matching
- No API keys exposed in Shopify Liquid or browser JavaScript

## 1. Create the Shopify custom app

In Shopify Admin create a custom app and give it:

- `read_products`
- `read_legal_policies` (recommended for returns/privacy/terms questions)

Install the app, then copy its Client ID and Client secret from the Shopify Dev Dashboard. The backend exchanges them for a 24-hour access token automatically.

The backend uses Shopify GraphQL Admin API `2026-07`.

## 2. Run the backend

```bash
cd backend
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Fill `.env`, then:

```powershell
python run.py
```

Check:

```text
http://127.0.0.1:8000/health
```

## 3. Build the RAG index

With the backend running:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/sync ^
  -H "X-Sync-Secret: YOUR_SYNC_SECRET"
```

Expected:

```json
{"ok":true,"documents_indexed":12}
```

The exact count depends on products, collections and policies.

## 4. Shopify frontend files

Copy:

- `shopify/snippets/lune-ai-concierge.liquid` → `snippets/lune-ai-concierge.liquid`
- `shopify/assets/lune-ai-concierge.css` → `assets/lune-ai-concierge.css`
- `shopify/assets/lune-ai-concierge.js` → `assets/lune-ai-concierge.js`

Then add this immediately before `</body>` in `layout/theme.liquid`:

```liquid
{% render 'lune-ai-concierge' %}
```

## 5. Deploy the backend

For production deploy `backend/` to a service that can run FastAPI.

After deployment, change this line inside `snippets/lune-ai-concierge.liquid`:

```liquid
{% assign lune_ai_api_url = 'https://YOUR-BACKEND-DOMAIN/api/chat' %}
```

to your real HTTPS endpoint.

Set `ALLOWED_ORIGINS` to your public store domain.

## Security

Never put `OPENAI_API_KEY` or `SHOPIFY_CLIENT_SECRET` in Liquid/JS.

Before public launch, add:
- rate limiting
- abuse protection / Turnstile
- request logging without storing sensitive customer content
- a scheduled sync whenever catalog data changes

## Next production upgrade

For a larger catalog, replace the SQLite brute-force vector search with Supabase pgvector or Qdrant. The API/UI can stay the same.
