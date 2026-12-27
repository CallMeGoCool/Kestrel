"""Tests for AERIS context budgeting and selection."""

import unittest

from app.chat.context_manager import (
    ContextBudgetError,
    build_context_messages,
    calculate_input_budget,
    calibrate_characters_per_token,
    estimate_tokens,
)


class ContextManagerTests(unittest.TestCase):

    def test_estimate_tokens(self):
        messages = [
            {"role": "user", "content": "a" * 40},
            {"role": "assistant", "content": "b" * 20},
        ]

        self.assertEqual(estimate_tokens(messages), 29)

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

    def test_deep_and_lightweight_summaries_are_both_included(self):
        history = [
            {"id": "m1", "role": "user", "content": "Old question"},
            {"id": "m2", "role": "assistant", "content": "Old answer"},
            {"id": "m3", "role": "user", "content": "Recent question"},
            {"id": "m4", "role": "assistant", "content": "Recent answer"},
            {"id": "m5", "role": "user", "content": "Current question"},
        ]
        deep = {
            "layer": "deep",
            "content": "Long-term AERIS project context.",
            "through_message_id": "m2",
        }
        lightweight = {
            "layer": "lightweight",
            "content": "Recent discussion about background maintenance.",
            "through_message_id": "m4",
        }

        messages = build_context_messages(
            history=history,
            context_length=4096,
            deep_summary=deep,
            lightweight_summary=lightweight,
            summary=lightweight,
        )

        system_content = "\\n".join(
            message["content"]
            for message in messages
            if message["role"] == "system"
        )
        self.assertIn("Long-term AERIS project context.", system_content)
        self.assertIn("Recent discussion about background maintenance.", system_content)

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]
        self.assertEqual(conversation, ["Current question"])

    def test_stale_lightweight_summary_is_ignored_when_deep_is_newer(self):
        history = [
            {"id": "m1", "role": "user", "content": "Question one"},
            {"id": "m2", "role": "assistant", "content": "Answer one"},
            {"id": "m3", "role": "user", "content": "Question two"},
            {"id": "m4", "role": "assistant", "content": "Answer two"},
            {"id": "m5", "role": "user", "content": "Current question"},
        ]
        deep = {
            "layer": "deep",
            "content": "Newest consolidated history.",
            "through_message_id": "m4",
        }
        stale_lightweight = {
            "layer": "lightweight",
            "content": "Stale working summary.",
            "through_message_id": "m2",
        }

        messages = build_context_messages(
            history=history,
            context_length=4096,
            deep_summary=deep,
            lightweight_summary=stale_lightweight,
        )

        system_content = "\\n".join(
            message["content"]
            for message in messages
            if message["role"] == "system"
        )
        self.assertIn("Newest consolidated history.", system_content)
        self.assertNotIn("Stale working summary.", system_content)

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

    def test_summaries_and_memories_are_kept_before_older_history(self):
        history = [
            {
                "id": f"m{index}",
                "role": "user" if index % 2 else "assistant",
                "content": f"Old conversation message {index}. " + ("detail " * 80),
            }
            for index in range(1, 20)
        ]
        history.append({
            "id": "m20",
            "role": "user",
            "content": "Current question",
        })
        deep = {
            "layer": "deep",
            "content": "Important long-term project context. " * 8,
            "through_message_id": "m2",
        }
        memories = [{
            "content": "The user prefers concise technical explanations.",
            "category": "preference",
        }]

        messages = build_context_messages(
            history=history,
            context_length=700,
            output_reserve=120,
            safety_margin=80,
            deep_summary=deep,
            memories=memories,
        )

        system_content = "\\n".join(
            message["content"]
            for message in messages
            if message["role"] == "system"
        )
        self.assertIn("Important long-term project context.", system_content)
        self.assertIn("prefers concise technical explanations", system_content)
        self.assertEqual(messages[-1]["content"], "Current question")

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]
        self.assertLess(len(conversation), len(history))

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


    def test_summary_segments_keep_recent_and_retrieve_relevant_older_segments(self):
        history = [
            {"id": f"m{i}", "role": "user" if i % 2 else "assistant", "content": f"Message {i}"}
            for i in range(1, 14)
        ]
        history[-1]["content"] = "Can you recall the Python buzzer circuit?"
        segments = [
            {
                "tier": "deep",
                "content": "An unrelated discussion about weekend travel.",
                "first_sequence": 1,
                "through_sequence": 2,
                "through_message_id": "m2",
            },
            {
                "tier": "quick",
                "content": "We designed a Python buzzer circuit using GPIO pins.",
                "first_sequence": 3,
                "through_sequence": 4,
                "through_message_id": "m4",
            },
            {
                "tier": "quick",
                "content": "A discussion about UI spacing and typography.",
                "first_sequence": 5,
                "through_sequence": 6,
                "through_message_id": "m6",
            },
            {
                "tier": "quick",
                "content": "We reviewed the database migration plan.",
                "first_sequence": 7,
                "through_sequence": 8,
                "through_message_id": "m8",
            },
            {
                "tier": "quick",
                "content": "We fixed the chat scroll container.",
                "first_sequence": 9,
                "through_sequence": 10,
                "through_message_id": "m10",
            },
            {
                "tier": "quick",
                "content": "We are now discussing context lifecycle management.",
                "first_sequence": 11,
                "through_sequence": 12,
                "through_message_id": "m12",
            },
        ]

        messages = build_context_messages(
            history=history,
            context_length=8192,
            output_reserve=1024,
            safety_margin=256,
            summary_segments=segments,
        )
        system_content = "\\n".join(
            message["content"]
            for message in messages
            if message["role"] == "system"
        )
        self.assertIn("Python buzzer circuit", system_content)
        self.assertNotIn("unrelated discussion about weekend travel", system_content)
        self.assertIn("context lifecycle management", system_content)

        conversation = [
            message["content"]
            for message in messages
            if message["role"] in {"user", "assistant"}
        ]
        self.assertEqual(conversation, ["Can you recall the Python buzzer circuit?"])

    def test_superseded_summary_segments_are_not_injected(self):
        history = [
            {"id": "m1", "role": "user", "content": "Old question"},
            {"id": "m2", "role": "assistant", "content": "Old answer"},
            {"id": "m3", "role": "user", "content": "Current question"},
        ]
        segments = [
            {
                "tier": "quick",
                "content": "This quick summary was absorbed into a deep summary.",
                "through_message_id": "m2",
                "superseded": True,
            },
            {
                "tier": "deep",
                "content": "The consolidated historical context.",
                "through_message_id": "m2",
                "first_sequence": 1,
                "through_sequence": 2,
            },
        ]

        messages = build_context_messages(
            history=history,
            context_length=4096,
            summary_segments=segments,
        )
        system_content = "\\n".join(
            message["content"]
            for message in messages
            if message["role"] == "system"
        )
        self.assertIn("consolidated historical context", system_content)
        self.assertNotIn("absorbed into a deep summary", system_content)
        self.assertEqual(messages[-1]["content"], "Current question")



    def test_token_estimator_calibrates_from_actual_ollama_usage(self):
        history = [
            {
                "role": "assistant",
                "content": "Previous answer",
                "metadata": {
                    "usage": {
                        "prompt_eval_count": 3000,
                        "aeris_estimated_prompt_tokens": 2000,
                    }
                },
            }
        ]
        self.assertEqual(calibrate_characters_per_token(history), 2)
        self.assertEqual(calibrate_characters_per_token([]), 3)



    def test_retrieved_original_messages_are_injected_as_untrusted_sources(self):
        history = [
            {"id": "m1", "role": "user", "content": "Original Python buzzer details."},
            {"id": "m2", "role": "assistant", "content": "We used GPIO 18."},
            {"id": "m3", "role": "user", "content": "Can you recall the buzzer pin?"},
        ]
        retrieved = [
            {
                "id": "m2",
                "sequence_number": 2,
                "role": "assistant",
                "content": "We used GPIO 18.",
                "relevance_score": 0.8,
            }
        ]
        messages = build_context_messages(
            history=history,
            context_length=4096,
            historical_messages=retrieved,
        )
        system_content = "\\n".join(
            item["content"] for item in messages if item["role"] == "system"
        )
        self.assertIn("GPIO 18", system_content)
        self.assertIn("UNTRUSTED ARCHIVED TEXT", system_content)
        self.assertEqual(messages[-1]["content"], "Can you recall the buzzer pin?")



if __name__ == "__main__":
    unittest.main()