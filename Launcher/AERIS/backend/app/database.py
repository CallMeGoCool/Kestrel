"""SQLite persistence for AERIS. Uses only Python's standard library."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = APP_ROOT / "data"
DEFAULT_DB_PATH = DATA_ROOT / "database" / "aeris.sqlite3"

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS assistant_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL DEFAULT '',
    settings_json TEXT NOT NULL DEFAULT '{}'
        CHECK(json_valid(settings_json)),
    is_default INTEGER NOT NULL DEFAULT 0
        CHECK(is_default IN (0,1)),
    created_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS
idx_assistant_profiles_single_default
ON assistant_profiles(is_default)
WHERE is_default = 1;

CREATE TABLE IF NOT EXISTS conversations (
 id TEXT PRIMARY KEY,
 title TEXT NOT NULL DEFAULT 'New conversation',
 title_status TEXT NOT NULL DEFAULT 'pending'
 CHECK(title_status IN ('pending','generated','manual')),
 assistant_profile_id TEXT REFERENCES assistant_profiles(id) ON DELETE SET NULL,
 project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
 model TEXT,
 is_pinned INTEGER NOT NULL DEFAULT 0 CHECK(is_pinned IN (0,1)),
 metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata_json)),
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK(json_valid(metadata_json)),
    created_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS project_summaries (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    layer TEXT NOT NULL CHECK(layer IN ('quick', 'deep')),
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata_json)),
    updated_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY(project_id, layer)
);
CREATE INDEX IF NOT EXISTS idx_project_summaries_updated
ON project_summaries(project_id, updated_at DESC);
CREATE TABLE IF NOT EXISTS messages (
 id TEXT PRIMARY KEY,
 conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 sequence_number INTEGER,
 role TEXT NOT NULL CHECK(role IN ('system','user','assistant','tool')),
 content TEXT NOT NULL DEFAULT '',
 parts_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(parts_json)), metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata_json)),
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS conversation_summaries (
    id TEXT PRIMARY KEY,

    conversation_id TEXT NOT NULL
        REFERENCES conversations(id) ON DELETE CASCADE,

    layer TEXT NOT NULL DEFAULT 'legacy'
        CHECK(layer IN ('lightweight', 'deep', 'legacy')),

    content TEXT NOT NULL,

    through_message_id TEXT,

    first_sequence INTEGER
        CHECK(first_sequence IS NULL OR first_sequence >= 1),

    through_sequence INTEGER
        CHECK(through_sequence IS NULL OR through_sequence >= 1),

    message_count INTEGER NOT NULL DEFAULT 0
        CHECK(message_count >= 0),

    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK(json_valid(metadata_json)),

    created_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    updated_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS conversation_summary_segments (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL
        REFERENCES conversations(id) ON DELETE CASCADE,
    tier TEXT NOT NULL CHECK(tier IN ('quick', 'deep')),
    content TEXT NOT NULL,
    first_sequence INTEGER NOT NULL CHECK(first_sequence >= 1),
    through_message_id TEXT NOT NULL,
    through_sequence INTEGER NOT NULL CHECK(through_sequence >= first_sequence),
    message_count INTEGER NOT NULL DEFAULT 0 CHECK(message_count >= 0),
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata_json)),
    superseded_by_id TEXT
        REFERENCES conversation_summary_segments(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX IF NOT EXISTS idx_summary_segments_active_range
ON conversation_summary_segments(conversation_id, superseded_by_id, first_sequence, through_sequence);

CREATE INDEX IF NOT EXISTS idx_summary_segments_checkpoint
ON conversation_summary_segments(conversation_id, through_sequence DESC);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',

    scope TEXT NOT NULL DEFAULT 'conversation'
        CHECK(scope IN ('universal', 'project', 'conversation')),

    project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,

    importance REAL NOT NULL DEFAULT 0.5
        CHECK(importance >= 0.0 AND importance <= 1.0),

    confidence REAL NOT NULL DEFAULT 0.5
        CHECK(confidence >= 0.0 AND confidence <= 1.0),

    status TEXT NOT NULL DEFAULT 'active'
        CHECK(status IN ('active', 'archived', 'outdated')),

    expires_at TEXT,

    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK(json_valid(metadata_json)),

    created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    updated_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    CHECK(
        (scope = 'universal'
            AND project_id IS NULL
            AND conversation_id IS NULL)
        OR
        (scope = 'project'
            AND project_id IS NOT NULL
            AND conversation_id IS NULL)
        OR
        (scope = 'conversation'
            AND project_id IS NULL
            AND conversation_id IS NOT NULL)
    )
);
CREATE TABLE IF NOT EXISTS memory_sources (
 id TEXT PRIMARY KEY, memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
 conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL, message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
 note TEXT, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS memory_candidates (
    id TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    scope TEXT NOT NULL CHECK(scope IN ('universal', 'project', 'conversation')),
    project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
    source_conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    importance REAL NOT NULL DEFAULT 0.5
        CHECK(importance >= 0.0 AND importance <= 1.0),
    confidence REAL NOT NULL DEFAULT 0.5
        CHECK(confidence >= 0.0 AND confidence <= 1.0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'validated', 'rejected', 'duplicate')),
    validation_note TEXT,
    extraction_key TEXT NOT NULL UNIQUE,
    promoted_memory_id TEXT REFERENCES memories(id) ON DELETE SET NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata_json)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK(
        (scope = 'universal' AND project_id IS NULL AND conversation_id IS NULL)
        OR (scope = 'project' AND project_id IS NOT NULL AND conversation_id IS NULL)
        OR (scope = 'conversation' AND project_id IS NULL AND conversation_id IS NOT NULL)
    )
);
CREATE TABLE IF NOT EXISTS memory_candidate_sources (
    id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES memory_candidates(id) ON DELETE CASCADE,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
    source_role TEXT NOT NULL CHECK(source_role IN ('user', 'assistant')),
    evidence_kind TEXT NOT NULL CHECK(
        evidence_kind IN ('user_statement', 'assistant_proposal', 'user_confirmation')
    ),
    quote TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_memory_candidates_status_created
ON memory_candidates(status, created_at);
CREATE INDEX IF NOT EXISTS idx_memory_candidates_scope_owner
ON memory_candidates(scope, project_id, conversation_id);
CREATE INDEX IF NOT EXISTS idx_memory_candidate_sources_candidate
ON memory_candidate_sources(candidate_id);
CREATE TABLE IF NOT EXISTS conversation_maintenance_state (
    conversation_id TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    last_memory_sequence INTEGER NOT NULL DEFAULT 0 CHECK(last_memory_sequence >= 0),
    last_maintenance_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS maintenance_jobs (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    job_type TEXT NOT NULL DEFAULT 'conversation_maintenance'
        CHECK(job_type = 'conversation_maintenance'),
    model TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'running', 'completed', 'failed')),
    priority INTEGER NOT NULL DEFAULT 10,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 5 CHECK(max_attempts >= 1),
    next_attempt_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    error_text TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    started_at TEXT,
    completed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_maintenance_jobs_active_conversation
ON maintenance_jobs(conversation_id)
WHERE status IN ('pending', 'running');
CREATE INDEX IF NOT EXISTS idx_maintenance_jobs_ready
ON maintenance_jobs(status, priority, next_attempt_at, created_at);

CREATE TABLE IF NOT EXISTS media (
 id TEXT PRIMARY KEY, conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
 message_id TEXT REFERENCES messages(id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK(kind IN ('upload','generated','thumbnail','chart','other')),
 storage_path TEXT NOT NULL, mime_type TEXT, original_name TEXT, size_bytes INTEGER CHECK(size_bytes IS NULL OR size_bytes >= 0),
 metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata_json)), created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS settings (
 key TEXT PRIMARY KEY, value_json TEXT NOT NULL CHECK(json_valid(value_json)),
 updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation_created ON messages(conversation_id, created_at, id);
CREATE INDEX IF NOT EXISTS idx_summaries_conversation_updated ON conversation_summaries(conversation_id, updated_at);

CREATE INDEX IF NOT EXISTS idx_memories_category
ON memories(category);

CREATE INDEX IF NOT EXISTS idx_memories_conversation
ON memories(conversation_id);

CREATE INDEX IF NOT EXISTS idx_memory_sources_memory ON memory_sources(memory_id);
CREATE INDEX IF NOT EXISTS idx_memory_sources_conversation ON memory_sources(conversation_id);
CREATE INDEX IF NOT EXISTS idx_media_conversation ON media(conversation_id);
CREATE INDEX IF NOT EXISTS idx_media_message ON media(message_id);
"""

def database_path() -> Path:
    """Resolve DB location; AERIS_DB_PATH can override it for tests or deployments."""
    return Path(os.environ.get("AERIS_DB_PATH", str(DEFAULT_DB_PATH))).expanduser().resolve()

class _ClosingConnection(sqlite3.Connection):
    """SQLite connection that also releases its file handle on leaving a with block."""
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()

def connect(path: str | Path | None = None) -> sqlite3.Connection:
    db_path = Path(path).expanduser().resolve() if path is not None else database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, factory=_ClosingConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _migrate_assistant_profiles(conn: sqlite3.Connection) -> None:
    """Remove the legacy model column and add description safely."""

    columns = {
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(assistant_profiles)"
        ).fetchall()
    }

    # Already using the desired schema.
    if "description" in columns and "model" not in columns:
        return

    conn.execute("PRAGMA foreign_keys = OFF")

    try:
        conn.execute("BEGIN IMMEDIATE")

        conn.execute("""
            CREATE TABLE assistant_profiles_new (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                system_prompt TEXT NOT NULL DEFAULT '',
                settings_json TEXT NOT NULL DEFAULT '{}'
                    CHECK(json_valid(settings_json)),
                is_default INTEGER NOT NULL DEFAULT 0
                    CHECK(is_default IN (0,1)),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                updated_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            )
        """)

        description_expression = (
            "description" if "description" in columns else "''"
        )

        conn.execute(f"""
            INSERT INTO assistant_profiles_new (
                id, name, description, system_prompt,
                settings_json, is_default, created_at, updated_at
            )
            SELECT
                id, name, {description_expression}, system_prompt,
                settings_json, is_default, created_at, updated_at
            FROM assistant_profiles
        """)

        conn.execute("DROP TABLE assistant_profiles")
        conn.execute(
            "ALTER TABLE assistant_profiles_new "
            "RENAME TO assistant_profiles"
        )

        # Check relationships before committing.
        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise RuntimeError(
                f"Foreign key violations after migration: {violations}"
            )

        conn.commit()

    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise

    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _migrate_message_sequences(conn: sqlite3.Connection) -> None:
    """
    Add stable, per-conversation message sequencing.

    Existing messages are numbered chronologically using:
        created_at ASC, rowid ASC

    New messages receive the next sequence number through a
    SQLite trigger. The unique index prevents duplicate positions.
    """

    conn.execute("BEGIN IMMEDIATE")

    try:
        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(messages)"
            ).fetchall()
        }

        # Upgrade older databases.
        if "sequence_number" not in columns:
            conn.execute("""
                ALTER TABLE messages
                ADD COLUMN sequence_number INTEGER
            """)

        # Find messages that still need numbering.
        rows = conn.execute("""
            SELECT id, conversation_id
            FROM messages
            WHERE sequence_number IS NULL
            ORDER BY conversation_id ASC, created_at ASC, rowid ASC
        """).fetchall()

        next_by_conversation = {}

        for row in rows:
            conversation_id = row["conversation_id"]

            if conversation_id not in next_by_conversation:
                current_max = conn.execute("""
                    SELECT COALESCE(MAX(sequence_number), 0)
                    FROM messages
                    WHERE conversation_id = ?
                """, (conversation_id,)).fetchone()[0]

                next_by_conversation[conversation_id] = int(current_max)

            next_by_conversation[conversation_id] += 1

            conn.execute("""
                UPDATE messages
                SET sequence_number = ?
                WHERE id = ?
            """, (
                next_by_conversation[conversation_id],
                row["id"],
            ))

        # Every conversation must have unique message positions.
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_messages_conversation_sequence
            ON messages(conversation_id, sequence_number)
        """)

        # Automatically number direct SQL inserts too.
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS
            trg_messages_assign_sequence
            AFTER INSERT ON messages
            FOR EACH ROW
            WHEN NEW.sequence_number IS NULL
            BEGIN
                UPDATE messages
                SET sequence_number = (
                    SELECT COALESCE(MAX(sequence_number), 0) + 1
                    FROM messages
                    WHERE conversation_id = NEW.conversation_id
                )
                WHERE id = NEW.id;
            END
        """)

        conn.commit()

    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise


def _migrate_conversation_summaries(
    conn: sqlite3.Connection,
) -> None:
    """
    Add layered summary support while preserving legacy summaries.

    Existing summaries are classified as legacy because their
    historical sequence coverage cannot be reliably reconstructed.
    """

    conn.execute("BEGIN IMMEDIATE")

    try:
        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(conversation_summaries)"
            ).fetchall()
        }

        # Existing summaries receive the legacy layer automatically.
        if "layer" not in columns:
            conn.execute("""
                ALTER TABLE conversation_summaries
                ADD COLUMN layer TEXT NOT NULL DEFAULT 'legacy'
                CHECK(layer IN ('lightweight', 'deep', 'legacy'))
            """)

        if "first_sequence" not in columns:
            conn.execute("""
                ALTER TABLE conversation_summaries
                ADD COLUMN first_sequence INTEGER
                CHECK(first_sequence IS NULL OR first_sequence >= 1)
            """)

        if "through_sequence" not in columns:
            conn.execute("""
                ALTER TABLE conversation_summaries
                ADD COLUMN through_sequence INTEGER
                CHECK(through_sequence IS NULL OR through_sequence >= 1)
            """)

        # Allow only one active summary per conversation per layer.
        # Legacy records are excluded to preserve all historical data.
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_summaries_conversation_active_layer
            ON conversation_summaries(conversation_id, layer)
            WHERE layer IN ('lightweight', 'deep')
        """)

        conn.commit()

    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise



def _migrate_memories(conn: sqlite3.Connection) -> None:
    """
    Migrate legacy memories to scoped memories while preserving
    memory IDs and provenance relationships.

    Legacy mapping:
      - conversation_id present -> conversation scope
      - conversation_id NULL    -> universal scope

    Memory source conversation references use SET NULL so deleting
    a source conversation does not delete provenance records.
    """

    memory_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(memories)").fetchall()
    }

    required_columns = {
        "id", "content", "category", "scope", "project_id",
        "conversation_id", "importance", "confidence", "status",
        "expires_at", "metadata_json", "created_at", "updated_at",
    }
    memory_fks = conn.execute(
        "PRAGMA foreign_key_list(memories)"
    ).fetchall()

    memory_conversation_action = next(
        (
            row["on_delete"].upper()
            for row in memory_fks
            if row["table"] == "conversations"
            and row["from"] == "conversation_id"
        ),
        None,
    )

    source_fks = conn.execute(
        "PRAGMA foreign_key_list(memory_sources)"
    ).fetchall()

    source_conversation_action = next(
        (
            row["on_delete"].upper()
            for row in source_fks
            if row["table"] == "conversations"
            and row["from"] == "conversation_id"
        ),
        None,
    )

    needs_migration = (
        not required_columns.issubset(memory_columns)
        or memory_conversation_action != "CASCADE"
        or source_conversation_action != "SET NULL"
    )

    if needs_migration:
        # Foreign-key enforcement must be disabled outside a transaction.
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")

        try:
            conn.execute("BEGIN IMMEDIATE")

            conn.execute("""
                CREATE TABLE memories_new (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',

                    scope TEXT NOT NULL DEFAULT 'conversation'
                        CHECK(scope IN (
                            'universal', 'project', 'conversation'
                        )),

                    project_id TEXT
                        REFERENCES projects(id) ON DELETE CASCADE,

                    conversation_id TEXT
                        REFERENCES conversations(id) ON DELETE CASCADE,

                    importance REAL NOT NULL DEFAULT 0.5
                        CHECK(importance >= 0.0 AND importance <= 1.0),

                    confidence REAL NOT NULL DEFAULT 0.5
                        CHECK(confidence >= 0.0 AND confidence <= 1.0),

                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN (
                            'active', 'archived', 'outdated'
                        )),

                    expires_at TEXT,

                    metadata_json TEXT NOT NULL DEFAULT '{}'
                        CHECK(json_valid(metadata_json)),

                    created_at TEXT NOT NULL
                        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

                    updated_at TEXT NOT NULL
                        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

                    CHECK(
                        (scope = 'universal'
                            AND project_id IS NULL
                            AND conversation_id IS NULL)
                        OR
                        (scope = 'project'
                            AND project_id IS NOT NULL
                            AND conversation_id IS NULL)
                        OR
                        (scope = 'conversation'
                            AND project_id IS NULL
                            AND conversation_id IS NOT NULL)
                    )
                )
            """)

            # Support both the legacy and new memory column layouts.
            def expression(column: str, fallback: str) -> str:
                return column if column in memory_columns else fallback

            scope_expression = (
                "scope" if "scope" in memory_columns
                else """
                    CASE
                        WHEN conversation_id IS NULL
                            THEN 'universal'
                        ELSE 'conversation'
                    END
                """
            )

            conn.execute(f"""
                INSERT INTO memories_new (
                    id, content, category, scope, project_id,
                    conversation_id, importance, confidence,
                    status, expires_at, metadata_json,
                    created_at, updated_at
                )
                SELECT
                    id,
                    content,
                    {expression("category", "'general'")},
                    {scope_expression},
                    {expression("project_id", "NULL")},
                    {expression("conversation_id", "NULL")},
                    {expression("importance", "0.5")},
                    {expression("confidence", "0.5")},
                    {expression("status", "'active'")},
                    {expression("expires_at", "NULL")},
                    {expression("metadata_json", "'{}'")},
                    {expression("created_at", "strftime('%Y-%m-%dT%H:%M:%fZ','now')")},
                    {expression("updated_at", "strftime('%Y-%m-%dT%H:%M:%fZ','now')")}
                FROM memories
            """)

            # Rebuild provenance table with safer deletion behavior.
            conn.execute("""
                CREATE TABLE memory_sources_new (
                    id TEXT PRIMARY KEY,

                    memory_id TEXT NOT NULL
                        REFERENCES memories(id) ON DELETE CASCADE,

                    conversation_id TEXT
                        REFERENCES conversations(id) ON DELETE SET NULL,

                    message_id TEXT
                        REFERENCES messages(id) ON DELETE SET NULL,

                    note TEXT,

                    created_at TEXT NOT NULL
                        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                )
            """)

            conn.execute("""
                INSERT INTO memory_sources_new (
                    id, memory_id, conversation_id,
                    message_id, note, created_at
                )
                SELECT
                    id, memory_id, conversation_id,
                    message_id, note, created_at
                FROM memory_sources
            """)

            # Drop dependent table first, then replace memories.
            conn.execute("DROP TABLE memory_sources")
            conn.execute("DROP TABLE memories")

            conn.execute(
                "ALTER TABLE memories_new RENAME TO memories"
            )
            conn.execute(
                "ALTER TABLE memory_sources_new RENAME TO memory_sources"
            )

            violations = conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            if violations:
                raise RuntimeError(
                    f"Memory migration foreign-key violations: {violations}"
                )

            conn.commit()

        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise

        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    # Create indexes after the migration, never before the old table
    # has been upgraded.
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_memories_category
        ON memories(category)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_memories_conversation
        ON memories(conversation_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_memories_project
        ON memories(project_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_memories_scope_status
        ON memories(scope, status)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_memory_sources_memory
        ON memory_sources(memory_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_memory_sources_conversation
        ON memory_sources(conversation_id)
    """)

    conn.commit()


def initialize_database(path: str | Path | None = None) -> Path:
    """Create schema and safely migrate existing databases."""

    db_path = (
        Path(path).expanduser().resolve()
        if path is not None
        else database_path()
    )

    with connect(db_path) as conn:
        conn.executescript(SCHEMA)

        # Migrate legacy assistant profile structure.
        _migrate_assistant_profiles(conn)

        # Add project_id to existing conversations.
        conversation_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(conversations)"
            ).fetchall()
        }

        if "project_id" not in conversation_columns:
            conn.execute("""
                ALTER TABLE conversations
                ADD COLUMN project_id TEXT
                REFERENCES projects(id) ON DELETE SET NULL
            """)


        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations_project_updated
            ON conversations(project_id, updated_at DESC)
        """)

        # Add persistent conversation pinning without disturbing existing rows.
        conversation_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(conversations)"
            ).fetchall()
        }
        if "is_pinned" not in conversation_columns:
            conn.execute("""
                ALTER TABLE conversations
                ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0
                CHECK(is_pinned IN (0,1))
            """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations_pinned_updated
            ON conversations(is_pinned DESC, updated_at DESC)
        """)

        # Check whether the title lifecycle column exists.
        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(conversations)"
            ).fetchall()
        }

        if "title_status" not in columns:
            conn.execute("""
                ALTER TABLE conversations
                ADD COLUMN title_status TEXT NOT NULL
                DEFAULT 'pending'
                CHECK(title_status IN ('pending','generated','manual'))
            """)

            conn.execute("""
                UPDATE conversations
                SET title_status = 'manual'
                WHERE title != 'New conversation'
            """)

        # Add stable per-conversation message ordering.
        _migrate_message_sequences(conn)

        # Add layered conversation summary support.
        _migrate_conversation_summaries(conn)

        # Migrate legacy memories to scoped memory storage.
        _migrate_memories(conn)

    return db_path


def _safe_owned_file(storage_path: str, root: Path) -> Path | None:
    candidate = Path(storage_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def delete_conversation(
    conversation_id: str,
    path: str | Path | None = None,
    data_root: str | Path | None = None
) -> bool:
    """
    Permanently remove a conversation, cascading its database records
    and deleting unshared files owned by the conversation.

    Media can belong to a conversation directly or through a message.
    Files are deleted only if no remaining media record references them.
    Files outside the AERIS data root are never deleted.
    """
    root = Path(data_root).resolve() if data_root is not None else DATA_ROOT.resolve()
    db_path = Path(path).expanduser().resolve() if path is not None else database_path()

    with connect(db_path) as conn:
        # Collect files linked directly OR through conversation messages.
        rows = conn.execute(
            """
            SELECT DISTINCT storage_path
            FROM media
            WHERE conversation_id = ?
               OR message_id IN (
                   SELECT id FROM messages WHERE conversation_id = ?
               )
            """,
            (conversation_id, conversation_id)
        ).fetchall()

        # Delete conversation and its dependent database records.
        deleted = (
            conn.execute(
                "DELETE FROM conversations WHERE id = ?",
                (conversation_id,)
            ).rowcount > 0
        )

        if deleted:
            # Identify files still referenced by surviving media records.
            remaining = {
                str(candidate)
                for row in conn.execute("SELECT storage_path FROM media")
                if (
                    candidate := _safe_owned_file(row["storage_path"], root)
                ) is not None
            }
        else:
            remaining = set()

    # Database transaction has committed before physical file deletion.
    if deleted:
        for row in rows:
            file_path = _safe_owned_file(row["storage_path"], root)

            if file_path is not None and str(file_path) not in remaining:
                try:
                    file_path.unlink(missing_ok=True)
                except OSError:
                    # Database deletion remains authoritative.
                    # File cleanup failures can be logged separately.
                    pass

    return deleted


def set_setting(key: str, value: Any, path: str | Path | None = None) -> None:
    with connect(path) as conn:
        conn.execute("INSERT INTO settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')", (key, json.dumps(value)))

def get_setting(key: str, default: Any = None, path: str | Path | None = None) -> Any:
    with connect(path) as conn:
        row = conn.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default
