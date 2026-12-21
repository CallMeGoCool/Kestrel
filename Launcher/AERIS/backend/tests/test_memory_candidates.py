"""Tests for evidence-backed memory candidate validation and promotion."""

import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.chat.conversations import add_message, create_conversation
from app.memory.candidates import (
    create_memory_candidate,
    get_memory_candidate,
    list_memory_candidates,
    review_memory_candidate,
)
from app.memory.service import get_memory, list_memories, list_memory_sources


class MemoryCandidateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "candidates.sqlite3"
        initialize_database(self.db)
        self.first = create_conversation(
            title="First", model="test-model", path=self.db
        )
        self.second = create_conversation(
            title="Second", model="test-model", path=self.db
        )

    def tearDown(self):
        self.temp.cleanup()

    def add(self, conversation, role, content):
        return add_message(
            conversation["id"], role, content, path=self.db
        )

    def test_exact_user_evidence_is_validated_and_promoted(self):
        message = self.add(
            self.first,
            "user",
            "I prefer Python for backend development.",
        )

        candidate = create_memory_candidate(
            "The user prefers Python for backend development.",
            [{
                "message_id": message["id"],
                "quote": "I prefer Python for backend development.",
                "kind": "user_statement",
            }],
            category="preference",
            scope="universal",
            importance=0.9,
            confidence=0.95,
            path=self.db,
        )

        self.assertEqual(candidate["status"], "validated")
        self.assertEqual(candidate["scope"], "universal")
        self.assertTrue(candidate["promoted_memory_id"])

        memory = get_memory(
            candidate["promoted_memory_id"],
            conversation_id=self.second["id"],
            path=self.db,
        )
        self.assertIsNotNone(memory)
        self.assertEqual(memory["content"], candidate["content"])

        sources = list_memory_sources(
            memory["id"],
            conversation_id=self.second["id"],
            path=self.db,
        )
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["message_id"], message["id"])
        self.assertIn("I prefer Python", sources[0]["note"])

    def test_assistant_only_evidence_remains_pending(self):
        message = self.add(
            self.first,
            "assistant",
            "I suggest using SQLite for local persistence.",
        )

        candidate = create_memory_candidate(
            "The project uses SQLite for local persistence.",
            [{
                "message_id": message["id"],
                "quote": "I suggest using SQLite for local persistence.",
                "kind": "assistant_proposal",
            }],
            category="technical_decision",
            path=self.db,
        )

        self.assertEqual(candidate["status"], "pending")
        self.assertIsNone(candidate["promoted_memory_id"])
        self.assertEqual(
            len(list_memories(conversation_id=self.first["id"], path=self.db)),
            0,
        )

    def test_assistant_proposal_with_user_confirmation_is_promoted(self):
        proposal = self.add(
            self.first,
            "assistant",
            "We can use SQLite as the local database.",
        )
        confirmation = self.add(
            self.first,
            "user",
            "Yes, let's use SQLite as the local database.",
        )

        candidate = create_memory_candidate(
            "The project uses SQLite as its local database.",
            [
                {
                    "message_id": proposal["id"],
                    "quote": "We can use SQLite as the local database.",
                    "kind": "assistant_proposal",
                },
                {
                    "message_id": confirmation["id"],
                    "quote": "Yes, let's use SQLite as the local database.",
                    "kind": "user_confirmation",
                },
            ],
            category="accepted_decision",
            scope="universal",
            path=self.db,
        )

        self.assertEqual(candidate["status"], "validated")
        self.assertIsNotNone(candidate["promoted_memory_id"])

    def test_unrelated_user_confirmation_does_not_validate_proposal(self):
        proposal = self.add(
            self.first, "assistant", "We can use SQLite as the local database."
        )
        unrelated = self.add(
            self.first, "user", "Yes, I enjoyed the weekend."
        )
        candidate = create_memory_candidate(
            "The project uses SQLite as its local database.",
            [
                {
                    "message_id": proposal["id"],
                    "quote": "We can use SQLite as the local database.",
                    "kind": "assistant_proposal",
                },
                {
                    "message_id": unrelated["id"],
                    "quote": "Yes, I enjoyed the weekend.",
                    "kind": "user_confirmation",
                },
            ],
            category="accepted_decision",
            path=self.db,
        )
        self.assertEqual(candidate["status"], "pending")
        self.assertIsNone(candidate["promoted_memory_id"])

    def test_inexact_evidence_quote_is_rejected(self):
        message = self.add(
            self.first,
            "user",
            "I prefer Python.",
        )

        with self.assertRaises(ValueError):
            create_memory_candidate(
                "The user prefers Python.",
                [{
                    "message_id": message["id"],
                    "quote": "I prefer Java.",
                    "kind": "user_statement",
                }],
                path=self.db,
            )

        self.assertEqual(list_memory_candidates(path=self.db), [])

    def test_evidence_role_must_match_evidence_kind(self):
        message = self.add(
            self.first,
            "assistant",
            "You prefer Python.",
        )

        with self.assertRaises(ValueError):
            create_memory_candidate(
                "The user prefers Python.",
                [{
                    "message_id": message["id"],
                    "quote": "You prefer Python.",
                    "kind": "user_statement",
                }],
                path=self.db,
            )

    def test_exact_duplicate_is_not_promoted_twice_and_adds_source(self):
        first_message = self.add(
            self.first, "user", "I prefer concise answers."
        )
        first = create_memory_candidate(
            "The user prefers concise answers.",
            [{
                "message_id": first_message["id"],
                "quote": "I prefer concise answers.",
                "kind": "user_statement",
            }],
            scope="universal",
            category="preference",
            path=self.db,
        )

        second_message = self.add(
            self.second, "user", "I prefer concise answers."
        )
        second = create_memory_candidate(
            "The user prefers concise answers.",
            [{
                "message_id": second_message["id"],
                "quote": "I prefer concise answers.",
                "kind": "user_statement",
            }],
            scope="universal",
            category="preference",
            path=self.db,
        )

        self.assertEqual(first["status"], "validated")
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(
            second["promoted_memory_id"],
            first["promoted_memory_id"],
        )

        memories = list_memories(
            conversation_id=self.first["id"],
            path=self.db,
        )
        self.assertEqual(len(memories), 1)

        sources = list_memory_sources(
            first["promoted_memory_id"],
            conversation_id=self.first["id"],
            path=self.db,
        )
        self.assertEqual(len(sources), 2)

    def test_related_memory_is_kept_pending_for_review(self):
        from app.memory.service import create_memory

        create_memory(
            "The user prefers Python for backend development.",
            scope="universal",
            category="preference",
            path=self.db,
        )
        message = self.add(
            self.first,
            "user",
            "I prefer Python for backend development tooling.",
        )

        candidate = create_memory_candidate(
            "The user prefers Python for backend development tooling.",
            [{
                "message_id": message["id"],
                "quote": "I prefer Python for backend development tooling.",
                "kind": "user_statement",
            }],
            scope="universal",
            category="preference",
            path=self.db,
        )

        self.assertEqual(candidate["status"], "pending")
        self.assertIn("related memory", candidate["validation_note"])

    def test_near_duplicate_is_kept_pending_instead_of_merged(self):
        from app.memory.service import create_memory

        existing_content = (
            "The user consistently prefers concise, direct, structured, "
            "practical answers when discussing technical projects, software "
            "architecture, debugging, implementation planning, model "
            "configuration, database design, testing strategy, and system "
            "integration."
        )
        candidate_content = (
            "The user consistently prefers concise, direct, structured, "
            "actionable answers when discussing technical projects, software "
            "architecture, debugging, implementation planning, model "
            "configuration, database design, testing strategy, and system "
            "integration."
        )
        create_memory(
            existing_content,
            scope="universal",
            category="preference",
            path=self.db,
        )
        message = self.add(
            self.first,
            "user",
            "I prefer actionable answers when discussing technical projects.",
        )

        candidate = create_memory_candidate(
            candidate_content,
            [{
                "message_id": message["id"],
                "quote": "I prefer actionable answers when discussing technical projects.",
                "kind": "user_statement",
            }],
            scope="universal",
            category="preference",
            path=self.db,
        )

        self.assertEqual(candidate["status"], "pending")
        self.assertIsNone(candidate["promoted_memory_id"])
        self.assertIn("near-duplicate", candidate["validation_note"])
        self.assertEqual(
            len(list_memories(conversation_id=self.first["id"], path=self.db)),
            1,
        )

    def test_manually_approved_near_duplicate_is_created_separately(self):
        from app.memory.service import create_memory

        existing_content = (
            "The user consistently prefers concise, direct, structured, "
            "practical answers when discussing technical projects, software "
            "architecture, debugging, implementation planning, model "
            "configuration, database design, testing strategy, and system "
            "integration."
        )
        candidate_content = (
            "The user consistently prefers concise, direct, structured, "
            "actionable answers when discussing technical projects, software "
            "architecture, debugging, implementation planning, model "
            "configuration, database design, testing strategy, and system "
            "integration."
        )
        create_memory(
            existing_content,
            scope="universal",
            category="preference",
            path=self.db,
        )
        message = self.add(
            self.first,
            "user",
            "I prefer actionable answers when discussing technical projects.",
        )

        candidate = create_memory_candidate(
            candidate_content,
            [{
                "message_id": message["id"],
                "quote": "I prefer actionable answers when discussing technical projects.",
                "kind": "user_statement",
            }],
            scope="universal",
            category="preference",
            path=self.db,
        )
        reviewed = review_memory_candidate(
            candidate["id"],
            "approve",
            path=self.db,
        )

        self.assertEqual(reviewed["status"], "validated")
        self.assertTrue(reviewed["promoted_memory_id"])
        self.assertNotEqual(
            reviewed["promoted_memory_id"],
            list_memories(conversation_id=self.first["id"], path=self.db)[0]["id"],
        )
        self.assertEqual(
            len(list_memories(conversation_id=self.first["id"], path=self.db)),
            2,
        )

    def test_contradictory_memory_is_kept_pending(self):
        from app.memory.service import create_memory

        create_memory(
            "The user prefers concise answers.",
            scope="universal",
            category="preference",
            path=self.db,
        )
        message = self.add(
            self.first, "user", "I do not prefer concise answers."
        )
        candidate = create_memory_candidate(
            "The user does not prefer concise answers.",
            [{
                "message_id": message["id"],
                "quote": "I do not prefer concise answers.",
                "kind": "user_statement",
            }],
            scope="universal",
            category="preference",
            path=self.db,
        )
        self.assertEqual(candidate["status"], "pending")
        self.assertIn("conflicting memory", candidate["validation_note"])

    def test_repeated_extraction_is_idempotent(self):
        message = self.add(
            self.first, "user", "I use SQLite."
        )
        evidence = [{
            "message_id": message["id"],
            "quote": "I use SQLite.",
            "kind": "user_statement",
        }]

        first = create_memory_candidate(
            "The user uses SQLite.",
            evidence,
            path=self.db,
        )
        second = create_memory_candidate(
            "The user uses SQLite.",
            evidence,
            path=self.db,
        )

        self.assertEqual(first["id"], second["id"])
        self.assertEqual(
            len(list_memory_candidates(status=None, path=self.db)),
            1,
        )

    def test_pending_candidate_can_be_manually_approved(self):
        proposal = self.add(
            self.first, "assistant", "Consider using SQLite."
        )
        candidate = create_memory_candidate(
            "The project may use SQLite.",
            [{
                "message_id": proposal["id"],
                "quote": "Consider using SQLite.",
                "kind": "assistant_proposal",
            }],
            path=self.db,
        )

        approved = review_memory_candidate(
            candidate["id"], "approve", path=self.db
        )

        self.assertEqual(approved["status"], "validated")
        self.assertIsNotNone(approved["promoted_memory_id"])

    def test_pending_candidate_can_be_rejected(self):
        proposal = self.add(
            self.first, "assistant", "Consider using SQLite."
        )
        candidate = create_memory_candidate(
            "The project may use SQLite.",
            [{
                "message_id": proposal["id"],
                "quote": "Consider using SQLite.",
                "kind": "assistant_proposal",
            }],
            path=self.db,
        )

        rejected = review_memory_candidate(
            candidate["id"], "reject", note="Not accepted.",
            path=self.db,
        )

        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["validation_note"], "Not accepted.")

    def test_only_pending_candidates_can_be_reviewed(self):
        message = self.add(
            self.first, "user", "I prefer Python."
        )
        candidate = create_memory_candidate(
            "The user prefers Python.",
            [{
                "message_id": message["id"],
                "quote": "I prefer Python.",
                "kind": "user_statement",
            }],
            path=self.db,
        )

        with self.assertRaises(ValueError):
            review_memory_candidate(
                candidate["id"], "approve", path=self.db
            )

    def test_candidate_evidence_must_belong_to_one_conversation(self):
        first_message = self.add(
            self.first, "user", "I prefer Python."
        )
        second_message = self.add(
            self.second, "user", "I prefer SQLite."
        )

        with self.assertRaises(ValueError):
            create_memory_candidate(
                "The user prefers Python and SQLite.",
                [
                    {
                        "message_id": first_message["id"],
                        "quote": "I prefer Python.",
                        "kind": "user_statement",
                    },
                    {
                        "message_id": second_message["id"],
                        "quote": "I prefer SQLite.",
                        "kind": "user_statement",
                    },
                ],
                path=self.db,
            )

    def test_candidate_lookup_and_status_filter(self):
        proposal = self.add(
            self.first, "assistant", "Consider using SQLite."
        )
        candidate = create_memory_candidate(
            "The project may use SQLite.",
            [{
                "message_id": proposal["id"],
                "quote": "Consider using SQLite.",
                "kind": "assistant_proposal",
            }],
            path=self.db,
        )

        self.assertEqual(
            get_memory_candidate(candidate["id"], path=self.db)["id"],
            candidate["id"],
        )
        self.assertEqual(
            [item["id"] for item in list_memory_candidates(path=self.db)],
            [candidate["id"]],
        )
        self.assertEqual(
            list_memory_candidates(status="validated", path=self.db),
            [],
        )


if __name__ == "__main__":
    unittest.main()
