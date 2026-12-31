
"""Assistant profile management for AERIS."""

import json
import uuid
from typing import Any

from app.database import connect


def _new_id() -> str:
    return str(uuid.uuid4())


def _row_to_profile(row) -> dict | None:
    if row is None:
        return None

    profile = dict(row)
    profile["settings"] = json.loads(profile.pop("settings_json"))
    profile["is_default"] = bool(profile["is_default"])

    return profile


def _validate_name(name: str) -> str:
    name = name.strip()

    if not name:
        raise ValueError("Assistant name cannot be empty.")

    if len(name) > 100:
        raise ValueError("Assistant name cannot exceed 100 characters.")

    return name


def create_profile(
    name: str,
    description: str = "",
    system_prompt: str = "",
    settings: dict[str, Any] | None = None,
    is_default: bool = False,
    path=None,
) -> dict:

    name = _validate_name(name)

    if settings is None:
        settings = {}

    if not isinstance(settings, dict):
        raise ValueError("Settings must be a dictionary.")

    profile_id = _new_id()

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        if is_default:
            conn.execute(
                "UPDATE assistant_profiles SET is_default = 0"
            )

        conn.execute(
            """
            INSERT INTO assistant_profiles (
                id, name, description, system_prompt,
                settings_json, is_default
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                profile_id,
                name,
                description.strip(),
                system_prompt,
                json.dumps(settings, ensure_ascii=False),
                int(is_default),
            ),
        )

        row = conn.execute(
            "SELECT * FROM assistant_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()

    return _row_to_profile(row)


def list_profiles(path=None) -> list[dict]:

    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM assistant_profiles
            ORDER BY is_default DESC, name COLLATE NOCASE
            """
        ).fetchall()

    return [_row_to_profile(row) for row in rows]


def get_profile(profile_id: str, path=None) -> dict | None:

    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM assistant_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()

    return _row_to_profile(row)


def update_profile(
    profile_id: str,
    changes: dict[str, Any],
    path=None,
) -> dict | None:

    allowed_fields = {
        "name",
        "description",
        "system_prompt",
        "settings",
    }

    unknown_fields = set(changes) - allowed_fields

    if unknown_fields:
        raise ValueError(
            f"Unsupported profile fields: {', '.join(sorted(unknown_fields))}"
        )

    if "name" in changes:
        changes["name"] = _validate_name(changes["name"])

    if "description" in changes:
        changes["description"] = changes["description"].strip()

    if "settings" in changes:
        if not isinstance(changes["settings"], dict):
            raise ValueError("Settings must be a dictionary.")

        changes["settings"] = json.dumps(
            changes["settings"],
            ensure_ascii=False,
        )

    if not changes:
        return get_profile(profile_id, path)

    column_mapping = {
        "name": "name",
        "description": "description",
        "system_prompt": "system_prompt",
        "settings": "settings_json",
    }

    assignments = [
        f"{column_mapping[field]} = ?"
        for field in changes
    ]

    values = list(changes.values())
    assignments.append(
        "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')"
    )

    with connect(path) as conn:
        cursor = conn.execute(
            f"""
            UPDATE assistant_profiles
            SET {', '.join(assignments)}
            WHERE id = ?
            """,
            (*values, profile_id),
        )

        if cursor.rowcount == 0:
            return None

        row = conn.execute(
            "SELECT * FROM assistant_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()

    return _row_to_profile(row)


def set_default_profile(profile_id: str, path=None) -> dict | None:

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        exists = conn.execute(
            "SELECT 1 FROM assistant_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()

        if exists is None:
            return None

        conn.execute(
            "UPDATE assistant_profiles SET is_default = 0"
        )

        conn.execute(
            """
            UPDATE assistant_profiles
            SET is_default = 1,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (profile_id,),
        )

        row = conn.execute(
            "SELECT * FROM assistant_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()

    return _row_to_profile(row)


def delete_profile(profile_id: str, path=None) -> bool:

    with connect(path) as conn:
        cursor = conn.execute(
            "DELETE FROM assistant_profiles WHERE id = ?",
            (profile_id,),
        )

    return cursor.rowcount > 0



def get_default_profile(path=None) -> dict | None:
    """Return the workspace's explicitly designated default assistant."""
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT *
            FROM assistant_profiles
            WHERE is_default = 1
            LIMIT 1
            """
        ).fetchone()
    return _row_to_profile(row)
