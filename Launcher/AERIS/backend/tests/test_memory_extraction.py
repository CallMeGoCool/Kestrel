"""Tests for LLM-assisted memory candidate extraction."""

import json
import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import add_message, create_conversation
from app.memory.extraction import (
    build_memory_extraction_prompt,
    extract_memory_candidates,
    parse_memory_extraction_output,
)
from app.memory.service import list_memories
from app.models.base import ChatChunk, ChatRequest, ModelProvider


class FakeProvider(ModelProvider):
    def __init__(self, output):
        self.outputs = list(output) if isinstance(output, list) else [output]
        self.request = None
        self.requests = []

    async def chat(self, request: ChatRequest):
        self.request = request
        self.requests.append(request)
        output = self.outputs.pop(0)
        yield ChatChunk(content=output, done=True)

    async def check_connection(self):
        return True


class MemoryExtractionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "extraction.sqlite3"
        initialize_database(self.db)
        self.conversation = create_conversation(
            title="Extraction test",
            model="test-model",
            path=self.db,
        )

    def tearDown(self):
        self.temp.cleanup()

    def add(self, role, content):
        return add_message(
            self.conversation["id"],
            role,
            content,
            path=self.db,
        )

    def test_prompt_contains_source_ids_roles_and_content(self):
        message = self.add("user", "I prefer concise answers.")

        prompt = build_memory_extraction_prompt(
            [{
                "id": message["id"],
                "role": "user",
                "content": message["content"],
            }]
        )

        self.assertEqual(prompt[0]["role"], "system")
        self.assertIn("evidence quotes", prompt[0]["content"].lower())
        self.assertIn(message["id"], prompt[1]["content"])
        self.assertIn("I prefer concise answers.", prompt[1]["content"])

    def test_prompt_rejects_empty_or_unusable_messages(self):
        with self.assertRaises(ValueError):
            build_memory_extraction_prompt([])
        with self.assertRaises(ValueError):
            build_memory_extraction_prompt([
                {"id": "m1", "role": "tool", "content": "ignored"}
            ])

    def test_parse_json_and_markdown_fence(self):
        payload = {"candidates": [{
            "content": "The user prefers concise answers.",
            "evidence": [],
        }]}
        output = "```json\n" + json.dumps(payload) + "\n```"
        parsed = parse_memory_extraction_output(output)
        self.assertEqual(len(parsed), 1)

    def test_invalid_json_and_missing_candidates_are_rejected(self):
        for output in ("not json", '{"other": []}', '{"candidates": "bad"}'):
            with self.subTest(output=output):
                with self.assertRaises(ValueError):
                    parse_memory_extraction_output(output)

    async def test_malformed_json_gets_one_format_repair_retry(self):
        message = self.add("user", "I prefer concise answers.")
        valid_output = json.dumps({
            "candidates": [{
                "content": "The user prefers concise answers.",
                "category": "preference",
                "scope": "universal",
                "evidence": [{
                    "message_id": message["id"],
                    "kind": "user_statement",
                    "quote": "I prefer concise answers.",
                }],
            }]
        })
        provider = FakeProvider(['{"candidates": [}', valid_output])

        stats = await extract_memory_candidates(
            provider,
            "test-model",
            [{
                "id": message["id"],
                "role": "user",
                "content": message["content"],
            }],
            path=self.db,
        )

        self.assertEqual(len(provider.requests), 2)
        self.assertFalse(provider.requests[1].think)
        self.assertIn("Repair", provider.requests[1].messages[0]["content"])
        self.assertEqual(stats["validated"], 1)

    async def test_extraction_promotes_exact_user_evidence(self):
        message = self.add("user", "I prefer concise answers.")
        output = json.dumps({
            "candidates": [{
                "content": "The user prefers concise answers.",
                "category": "preference",
                "scope": "universal",
                "importance": 0.8,
                "confidence": 0.95,
                "evidence": [{
                    "message_id": message["id"],
                    "kind": "user_statement",
                    "quote": "I prefer concise answers.",
                }],
            }]
        })
        provider = FakeProvider(output)

        stats = await extract_memory_candidates(
            provider,
            "test-model",
            [{
                "id": message["id"],
                "role": "user",
                "content": message["content"],
            }],
            path=self.db,
        )

        self.assertFalse(provider.request.think)
        self.assertEqual(stats["extracted"], 1)
        self.assertEqual(stats["validated"], 1)
        self.assertEqual(
            len(list_memories(conversation_id=self.conversation["id"], path=self.db)),
            1,
        )

    async def test_project_decision_cannot_be_promoted_to_universal_scope(self):
        message = self.add("user", "The AERIS project uses SQLite.")
        output = json.dumps({
            "candidates": [{
                "content": "The AERIS project uses SQLite.",
                "category": "technical_decision",
                "scope": "universal",
                "evidence": [{
                    "message_id": message["id"],
                    "kind": "user_statement",
                    "quote": "The AERIS project uses SQLite.",
                }],
            }]
        })
        stats = await extract_memory_candidates(
            FakeProvider(output),
            "test-model",
            [{
                "id": message["id"],
                "role": "user",
                "content": message["content"],
            }],
            path=self.db,
        )

        memories = list_memories(
            conversation_id=self.conversation["id"],
            path=self.db,
        )
        self.assertEqual(stats["validated"], 1)
        self.assertEqual(len(memories), 1)
        self.assertEqual(memories[0]["scope"], "conversation")

    async def test_assistant_only_extraction_stays_pending(self):
        message = self.add("assistant", "I suggest using SQLite.")
        output = json.dumps({
            "candidates": [{
                "content": "The project uses SQLite.",
                "category": "technical_decision",
                "scope": "conversation",
                "evidence": [{
                    "message_id": message["id"],
                    "kind": "assistant_proposal",
                    "quote": "I suggest using SQLite.",
                }],
            }]
        })
        stats = await extract_memory_candidates(
            FakeProvider(output),
            "test-model",
            [{
                "id": message["id"],
                "role": "assistant",
                "content": message["content"],
            }],
            path=self.db,
        )

        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["validated"], 0)
        self.assertEqual(
            list_memories(conversation_id=self.conversation["id"], path=self.db),
            [],
        )

    async def test_invalid_source_quote_is_skipped_without_promotion(self):
        message = self.add("user", "I prefer Python.")
        output = json.dumps({
            "candidates": [{
                "content": "The user prefers Java.",
                "category": "preference",
                "scope": "universal",
                "evidence": [{
                    "message_id": message["id"],
                    "kind": "user_statement",
                    "quote": "I prefer Java.",
                }],
            }]
        })
        stats = await extract_memory_candidates(
            FakeProvider(output),
            "test-model",
            [{
                "id": message["id"],
                "role": "user",
                "content": message["content"],
            }],
            path=self.db,
        )

        self.assertEqual(stats["invalid"], 1)
        self.assertEqual(stats["validated"], 0)
        self.assertEqual(
            list_memories(conversation_id=self.conversation["id"], path=self.db),
            [],
        )


if __name__ == "__main__":
    unittest.main()
