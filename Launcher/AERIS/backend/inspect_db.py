
import sqlite3
from pathlib import Path
from app.database import database_path

db = Path(database_path()).resolve()
backup = db.parent / "aeris_backup_before_memory_migration.sqlite3"

print("DATABASE:", db)
print("EXISTS:", db.exists())
print("SIZE:", db.stat().st_size if db.exists() else "Missing")
print("PREVIOUS BACKUP EXISTS:", backup.exists())

if not db.exists():
    raise SystemExit("Database not found.")

conn = sqlite3.connect(
    f"file:{db.as_posix()}?mode=ro",
    uri=True
)
conn.row_factory = sqlite3.Row

print("\n--- MEMORY COUNTS ---")
for table in ("memories", "memory_sources"):
    count = conn.execute(
        f"SELECT COUNT(*) FROM {table}"
    ).fetchone()[0]
    print(f"{table}: {count}")

print("\n--- MEMORY FOREIGN KEYS ---")
for table in ("memories", "memory_sources"):
    print(f"\n{table}:")
    for row in conn.execute(
        f"PRAGMA foreign_key_list({table})"
    ):
        print(
            f"  {row['from']} -> {row['table']}.{row['to']}"
            f" | ON DELETE {row['on_delete']}"
        )

print("\n--- DATABASE INTEGRITY ---")
print("Integrity:", conn.execute(
    "PRAGMA integrity_check"
).fetchone()[0])

violations = conn.execute(
    "PRAGMA foreign_key_check"
).fetchall()

print("Foreign key violations:", len(violations))

conn.close()
