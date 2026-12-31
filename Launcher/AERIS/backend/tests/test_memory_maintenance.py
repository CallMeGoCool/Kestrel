"""Integration tests for background summary and memory maintenance."""

import json
import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import add_message, create_conversation, get_messages
from app.chat.summaries import create_summary, get_summary
from app.memory.jobs import (
    enqueue_conversation_maintenance,
    get_maintenance_state,
)
from app.memory.maintenance import (
    _build_extraction_batches,
    _extraction_batch_char_budget,
    process_conversation_maintenance_job,
)
from app.memory.service import list_memories
from app.models.base import ChatChunk, ChatRequest, ModelProvider


class ScriptedProvider(ModelProvider):
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def get_context_length(self, model):
        return 4096

    async def chat(self, request: ChatRequest):
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("Unexpected model request.")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        yield ChatChunk(content=response)
        yield ChatChunk(done=True)

    async def check_connection(self):
        return True


class MemoryMaintenanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "maintenance.sqlite3"
        initialize_database(self.db)
        self.conversation = create_conversation(
            title="Maintenance test",
            model="test-model",
            path=self.db,
        )
        self.conversation_id = self.conversation["id"]
        self.history = []
        for index in range(1, 21):
            role = "user" if index % 2 else "assistant"
            content = (
                "I prefer concise answers."
                if index == 1
                else f"Conversation message {index}."
            )
            self.history.append(
                add_message(
                    self.conversation_id,
                    role,
                    content,
                    path=self.db,
                )
            )

    def tearDown(self):
        self.temp.cleanup()

    def seed_deep_and_lightweight_summaries(self):
        create_summary(
            self.conversation_id,
            "Deep historical context.",
            self.history[3]["id"],
            metadata={
                "lightweight_updates_since_deep": 3,
                "deep_consolidations": 0,
                "total_updates": 3,
            },
            layer="deep",
            path=self.db,
        )
        create_summary(
            self.conversation_id,
            "Recent lightweight context.",
            self.history[7]["id"],
            metadata={
                "lightweight_updates_since_deep": 3,
                "deep_consolidations": 0,
                "total_updates": 3,
            },
            layer="lightweight",
            path=self.db,
        )

    async def test_deep_consolidation_then_memory_extraction(self):
        self.seed_deep_and_lightweight_summaries()
        evidence = {
            "candidates": [{
                "content": "The user prefers concise answers.",
                "category": "preference",
                "scope": "universal",
                "importance": 0.8,
                "confidence": 0.95,
                "evidence": [{
                    "message_id": self.history[0]["id"],
                    "kind": "user_statement",
                    "quote": "I prefer concise answers.",
                }],
            }]
        }
        provider = ScriptedProvider([
            "Consolidated deep historical summary.",
            json.dumps(evidence),
        ])

        result = await process_conversation_maintenance_job(
            {
                "conversation_id": self.conversation_id,
                "model": "test-model",
            },
            provider,
            path=self.db,
        )

        deep = get_summary(
            self.conversation_id, path=self.db, layer="deep"
        )
        lightweight = get_summary(
            self.conversation_id, path=self.db, layer="lightweight"
        )
        memories = list_memories(
            conversation_id=self.conversation_id,
            path=self.db,
        )
        state = get_maintenance_state(
            self.conversation_id, path=self.db
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["validated_memories"], 1)
        self.assertEqual(deep["content"], "Consolidated deep historical summary.")
        self.assertIsNone(lightweight)
        self.assertEqual(len(memories), 1)
        self.assertEqual(state["last_memory_sequence"], self.history[-1]["sequence_number"])
        self.assertFalse(provider.requests[0].think)
        self.assertFalse(provider.requests[1].think)

    async def test_extraction_failure_does_not_advance_memory_cursor(self):
        self.seed_deep_and_lightweight_summaries()
        provider = ScriptedProvider([
            "Consolidated deep historical summary.",
            RuntimeError("Extraction model unavailable"),
        ])
        job = enqueue_conversation_maintenance(
            self.conversation_id,
            "test-model",
            path=self.db,
        )

        with self.assertRaises(RuntimeError):
            await process_conversation_maintenance_job(
                job,
                provider,
                path=self.db,
            )

        deep = get_summary(
            self.conversation_id, path=self.db, layer="deep"
        )
        state = get_maintenance_state(
            self.conversation_id, path=self.db
        )

        self.assertIsNotNone(deep)
        self.assertEqual(state["last_memory_sequence"], 0)

    def test_extraction_batches_preserve_long_message_tail(self):
        long_content = "A" * 13000 + "UNIQUE_TAIL_EVIDENCE"
        batches = _build_extraction_batches([{
            "id": "long-message",
            "role": "user",
            "content": long_content,
            "sequence_number": 1,
        }])
        chunks = [
            message["content"]
            for batch in batches
            for message in batch
        ]
        self.assertEqual("".join(chunks), long_content)
        self.assertTrue(all(
            message["id"] == "long-message"
            for batch in batches for message in batch
        ))
        self.assertIn("UNIQUE_TAIL_EVIDENCE", chunks[-1])

    def test_extraction_batch_budget_shrinks_for_smaller_contexts(self):
        small = _extraction_batch_char_budget(2048)
        normal = _extraction_batch_char_budget(4096)
        large = _extraction_batch_char_budget(8192)

        self.assertGreaterEqual(small, 512)
        self.assertLess(small, normal)
        self.assertLessEqual(normal, large)
        self.assertLessEqual(large, 12000)

    def test_extraction_batches_honor_dynamic_character_budget(self):
        content = "A" * 2500 + "TAIL"
        batches = _build_extraction_batches(
            [{
                "id": "bounded-message",
                "role": "user",
                "content": content,
                "sequence_number": 1,
            }],
            max_chars=1000,
        )
        chunks = [
            message["content"]
            for batch in batches
            for message in batch
        ]

        self.assertEqual("".join(chunks), content)
        self.assertTrue(all(len(chunk) <= 1000 for chunk in chunks))
        self.assertEqual(chunks[-1][-4:], "TAIL")

    def test_extraction_batches_are_bounded_and_preserve_source_ids(self):
        messages = [
            {
                "id": f"m{index}",
                "role": "user",
                "content": "x" * 100,
                "sequence_number": index,
            }
            for index in range(1, 30)
        ]

        batches = _build_extraction_batches(messages)

        self.assertGreater(len(batches), 1)
        flattened = [message["id"] for batch in batches for message in batch]
        self.assertEqual(flattened, [message["id"] for message in messages])
        self.assertTrue(
            all(len(batch) <= 24 for batch in batches)
        )

    async def test_lightweight_summary_checkpoint_triggers_memory_extraction(self):
        evidence = {
            "candidates": [{
                "content": "The user prefers concise answers.",
                "category": "preference",
                "scope": "universal",
                "importance": 0.8,
                "confidence": 0.95,
                "evidence": [{
                    "message_id": self.history[0]["id"],
                    "kind": "user_statement",
                    "quote": "I prefer concise answers.",
                }],
            }]
        }
        provider = ScriptedProvider([
            "Initial lightweight working summary.",
            json.dumps(evidence),
        ])
        result = await process_conversation_maintenance_job(
            {
                "conversation_id": self.conversation_id,
                "model": "test-model",
            },
            provider,
            path=self.db,
        )

        lightweight = get_summary(
            self.conversation_id, path=self.db, layer="lightweight"
        )
        memories = list_memories(
            conversation_id=self.conversation_id,
            path=self.db,
        )
        state = get_maintenance_state(
            self.conversation_id, path=self.db
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["validated_memories"], 1)
        self.assertEqual(len(provider.requests), 2)
        self.assertIsNotNone(lightweight)
        self.assertEqual(len(memories), 1)
        self.assertEqual(
            state["last_memory_sequence"],
            self.history[-1]["sequence_number"],
        )


if __name__ == "__main__":
    unittest.main()
