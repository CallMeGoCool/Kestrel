"""Tests for scoped memory management endpoints and review filtering."""

import os
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

from app.database import initialize_database
from app.chat.conversations import add_message, create_conversation
from app.api.memory import (
    MemoryUpdatePayload,
    delete_memory_record,
    get_candidates,
    update_memory_record,
)
from app.memory.candidates import create_memory_candidate
from app.memory.service import add_memory_source, create_memory, get_memory


class MemoryManagementApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "memory-management.sqlite3"
        self.previous_db = os.environ.get("AERIS_DB_PATH")
        os.environ["AERIS_DB_PATH"] = str(self.db)
        initialize_database(self.db)
        self.first = create_conversation(
            title="First conversation", model="test-model", path=self.db
        )
        self.second = create_conversation(
            title="Second conversation", model="test-model", path=self.db
        )

    def tearDown(self):
        if self.previous_db is None:
            os.environ.pop("AERIS_DB_PATH", None)
        else:
            os.environ["AERIS_DB_PATH"] = self.previous_db
        self.temp.cleanup()

    async def test_memory_can_be_edited_archived_and_provenance_is_preserved(self):
        message = add_message(
            self.first["id"], "user", "I prefer concise answers.", path=self.db
        )
        memory = create_memory(
            "The user prefers concise answers.",
            scope="conversation",
            conversation_id=self.first["id"],
            category="preference",
            path=self.db,
        )
        add_memory_source(
            memory["id"],
            conversation_id=self.first["id"],
            message_id=message["id"],
            note="user_statement: I prefer concise answers.",
            path=self.db,
        )

        result = await update_memory_record(
            memory["id"],
            MemoryUpdatePayload(
                content="The user prefers concise, structured answers.",
                status="archived",
                expires_at="2030-12-31T23:59:59Z",
            ),
            conversation_id=self.first["id"],
        )

        self.assertEqual(
            result["memory"]["content"],
            "The user prefers concise, structured answers.",
        )
        self.assertEqual(result["memory"]["status"], "archived")
        self.assertEqual(result["memory"]["expires_at"], "2030-12-31T23:59:59Z")
        self.assertEqual(len(result["memory"]["sources"]), 1)
        self.assertEqual(result["memory"]["sources"][0]["message_id"], message["id"])

    async def test_memory_update_cannot_cross_conversation_scope(self):
        memory = create_memory(
            "Private memory",
            scope="conversation",
            conversation_id=self.first["id"],
            path=self.db,
        )

        with self.assertRaises(HTTPException) as raised:
            await update_memory_record(
                memory["id"],
                MemoryUpdatePayload(content="Changed from another chat"),
                conversation_id=self.second["id"],
            )
        self.assertEqual(raised.exception.status_code, 404)

    async def test_memory_can_be_deleted_permanently(self):
        memory = create_memory(
            "Temporary memory",
            scope="conversation",
            conversation_id=self.first["id"],
            path=self.db,
        )

        result = await delete_memory_record(
            memory["id"], conversation_id=self.first["id"]
        )
        self.assertTrue(result["deleted"])
        self.assertIsNone(
            get_memory(
                memory["id"],
                conversation_id=self.first["id"],
                path=self.db,
            )
        )

    async def test_pending_candidates_can_be_filtered_to_active_conversation(self):
        first_message = add_message(
            self.first["id"], "assistant", "I suggest using SQLite.", path=self.db
        )
        second_message = add_message(
            self.second["id"], "assistant", "I suggest using PostgreSQL.", path=self.db
        )
        first_candidate = create_memory_candidate(
            "The first project may use SQLite.",
            [{
                "message_id": first_message["id"],
                "kind": "assistant_proposal",
                "quote": "I suggest using SQLite.",
            }],
            path=self.db,
        )
        create_memory_candidate(
            "The second project may use PostgreSQL.",
            [{
                "message_id": second_message["id"],
                "kind": "assistant_proposal",
                "quote": "I suggest using PostgreSQL.",
            }],
            path=self.db,
        )

        result = await get_candidates(
            status="pending",
            conversation_id=self.first["id"],
            limit=100,
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["candidates"][0]["id"], first_candidate["id"])


if __name__ == "__main__":
    unittest.main()
