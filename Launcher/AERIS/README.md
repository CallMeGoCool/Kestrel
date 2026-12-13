# AERIS

AERIS is a local AI workspace with a Vite frontend and FastAPI backend. This project uses Python's built-in `sqlite3` for persistence; no database package is needed.

## SQLite foundation

The database initializes lazily at `data/database/aeris.sqlite3` the first time the initializer runs. Set `AERIS_DB_PATH` to use another location. Schema creation is repeatable and enables SQLite foreign keys on every connection.

The schema separates original messages, rolling conversation summaries, and persistent memories. Conversation-scoped rows cascade when their conversation is deleted; independent memories and shared media (rows without a conversation owner) remain. `delete_conversation` permanently deletes the conversation and its dependent rows, then removes in-root files when no remaining media row references them. File paths outside the configured AERIS data root are never unlinked.

### Initialize and verify

From PowerShell:

```powershell
& "C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1"
Set-Location C:\AI_Studio\Launcher\AERIS\backend
python -c "from app.database import initialize_database; print(initialize_database())"
python -m unittest discover -s tests -v
```

To use the database from backend code:

```python
from app.database import connect, initialize_database

initialize_database()
with connect() as db:
    conversations = db.execute(
        "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC"
    ).fetchall()
```

Store JSON-compatible settings with `set_setting` / `get_setting`; JSON columns are validated by SQLite. Keep original messages as the archive when creating summaries. Conversation deletion should be presented as a confirmed, permanent user action in the application layer.

## Existing services

Frontend and backend scaffolds remain independently runnable. Backend command:

```powershell
& "C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1"
Set-Location C:\AI_Studio\Launcher\AERIS\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

Frontend setup/use instructions remain in `frontend/README.md`.
