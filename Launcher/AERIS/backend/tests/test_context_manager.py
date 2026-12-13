"""Tests for AERIS context budgeting and selection."""

import unittest

from app.chat.context_manager import (
    ContextBudgetError,
    build_context_messages,
    calculate_input_budget,
    estimate_tokens,
)


class ContextManagerTests(unittest.TestCase):

    def test_estimate_tokens(self):
        messages = [
            {"role": "user", "content": "a" * 40},
            {"role": "assistant", "content": "b" * 20},
        ]

        self.assertEqual(estimate_tokens(messages), 23)

    def test_empty_messages_use_no_tokens(self):
        self.assertEqual(estimate_tokens([]), 0)

    def test_invalid_characters_per_token(self):
        with self.assertRaises(ValueError):
            estimate_tokens([], characters_per_token=0)

    def test_calculate_input_budget(self):
        self.assertEqual(
            calculate_input_budget(8192, 1024, 256),
            6912,
        )

    def test_invalid_input_budget(self):
        with self.assertRaises(ValueError):
            calculate_input_budget(1024, 1024, 256)

    def test_latest_user_message_is_preserved(self):
        history = [
            {"role": "user", "content": "Old question"},
            {"role": "assistant", "content": "Old answer"},
            {"role": "user", "content": "Current question"},
        ]

        messages = build_context_messages(
            history=history,
            context_length=4096,
            output_reserve=512,
            safety_margin=128,
        )

        self.assertEqual(
            messages[-1]["content"],
            "Current question",
        )

    def test_recent_history_is_preserved_in_order(self):
        history = [
            {"role": "user", "content": "Question 1"},
            {"role": "assistant", "content": "Answer 1"},
            {"role": "user", "content": "Question 2"},
            {"role": "assistant", "content": "Answer 2"},
            {"role": "user", "content": "Question 3"},
        ]

        messages = build_context_messages(
            history=history,
            context_length=4096,
            output_reserve=512,
            safety_margin=128,
        )

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]

        self.assertEqual(
            conversation,
            [
                "Question 1",
                "Answer 1",
                "Question 2",
                "Answer 2",
                "Question 3",
            ],
        )

    def test_old_history_is_dropped_when_budget_is_limited(self):
        history = [
            {"role": "user", "content": "A" * 200},
            {"role": "assistant", "content": "B" * 200},
            {"role": "user", "content": "C" * 200},
            {"role": "assistant", "content": "D" * 200},
            {"role": "user", "content": "Current question"},
        ]

        messages = build_context_messages(
            history=history,
            context_length=180,
            output_reserve=40,
            safety_margin=20,
        )

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]

        self.assertEqual(conversation[-1], "Current question")
        self.assertLess(len(conversation), len(history))

    def test_assistant_profile_is_preserved(self):
        profile = {
            "system_prompt": "You are AERIS.",
        }

        messages = build_context_messages(
            history=[
                {"role": "user", "content": "Hello"},
            ],
            context_length=4096,
            assistant_profile=profile,
        )

        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[0]["content"], "You are AERIS.")

    def test_summary_is_included(self):
        history = [
            {
                "id": "m1",
                "role": "user",
                "content": "Old question",
            },
            {
                "id": "m2",
                "role": "assistant",
                "content": "Old answer",
            },
            {
                "id": "m3",
                "role": "user",
                "content": "Current question",
            },
        ]

        summary = {
            "content": "The user previously discussed project planning.",
            "through_message_id": "m2",
        }

        messages = build_context_messages(
            history=history,
            summary=summary,
            context_length=4096,
            output_reserve=512,
            safety_margin=128,
        )

        system_contents = [
            message["content"]
            for message in messages
            if message["role"] == "system"
        ]

        self.assertTrue(
            any("project planning" in content for content in system_contents)
        )

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]

        self.assertEqual(conversation, ["Current question"])

    def test_summary_checkpoint_can_reference_system_message(self):
        history = [
            {
                "id": "m1",
                "role": "system",
                "content": "Internal instruction",
            },
            {
                "id": "m2",
                "role": "user",
                "content": "Current question",
            },
        ]

        summary = {
            "content": "Earlier context.",
            "through_message_id": "m1",
        }

        messages = build_context_messages(
            history=history,
            summary=summary,
            context_length=4096,
        )

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]

        self.assertEqual(conversation, ["Current question"])

    def test_missing_summary_checkpoint_is_rejected(self):
        history = [
            {"id": "m1", "role": "user", "content": "Hello"},
        ]

        summary = {
            "content": "Old context.",
            "through_message_id": "missing",
        }

        with self.assertRaises(ValueError):
            build_context_messages(
                history=history,
                summary=summary,
                context_length=4096,
            )

    def test_relevant_memories_are_included(self):
        memories = [
            {
                "content": "The user is building AERIS.",
                "category": "project",
            },
        ]

        messages = build_context_messages(
            history=[
                {"role": "user", "content": "Continue the project."},
            ],
            memories=memories,
            context_length=4096,
        )

        system_contents = [
            message["content"]
            for message in messages
            if message["role"] == "system"
        ]

        self.assertTrue(
            any("building AERIS" in content for content in system_contents)
        )

    def test_latest_message_exceeding_budget_raises_error(self):
        history = [
            {
                "role": "user",
                "content": "A" * 2000,
            },
        ]

        with self.assertRaises(ContextBudgetError):
            build_context_messages(
                history=history,
                context_length=100,
                output_reserve=20,
                safety_margin=20,
            )

    def test_original_history_is_not_modified(self):
        history = [
            {"role": "user", "content": "Old question"},
            {"role": "assistant", "content": "Old answer"},
            {"role": "user", "content": "Current question"},
        ]

        original = [message.copy() for message in history]

        build_context_messages(
            history=history,
            context_length=4096,
        )

        self.assertEqual(history, original)


if __name__ == "__main__":
    unittest.main()