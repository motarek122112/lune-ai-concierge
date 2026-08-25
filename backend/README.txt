LUNE Render patch

Copy these files into the CURRENT backend folder:
- app/main.py -> replace existing app/main.py
- .gitignore -> add at backend root
- .python-version -> add at backend root
- render.yaml -> add at backend root

Do NOT upload your .env or .venv folder to GitHub.
The .gitignore in this patch prevents that.

Render notes:
- AUTO_SYNC_ON_STARTUP=true rebuilds the local SQLite RAG index if the filesystem is empty after a cold start.
- The Render build command pre-downloads/caches the local embedding model in the deployed image.
- Secret values are entered in Render, not committed to GitHub.
