"""Tests for selective retrieval of archived conversation messages."""

import unittest

from app.chat.history_retrieval import retrieve_historical_messages


class HistoricalMessageRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            {
                "id": f"m{index}",
                "sequence_number": index,
                "role": "user" if index % 2 else "assistant",
                "content": content,
            }
            for index, content in enumerate([
                "We planned a weekend trip.",
                "The hotel was near the beach.",
                "I built a Python buzzer project using GPIO pins.",
                "The circuit used a pull-down resistor.",
                "We later adjusted the chat interface.",
                "The database stores conversation messages.",
                "Recent discussion about unrelated typography.",
                "Another recent message about the sidebar.",
                "The latest question is about historical retrieval.",
                "Here is the latest assistant reply.",
            ], start=1)
        ]

    def test_retrieves_relevant_older_original_messages(self):
        results = retrieve_historical_messages(
            self.history,
            "Can you recall the Python buzzer GPIO circuit pull-down resistor project?",
            recent_messages_to_skip=4,
        )
        ids = [item["id"] for item in results]
        self.assertIn("m3", ids)
        self.assertIn("m4", ids)
        self.assertTrue(all(item["sequence_number"] <= 6 for item in results))

    def test_does_not_inject_unrelated_older_messages(self):
        results = retrieve_historical_messages(
            self.history,
            "What did we decide about the database schema?",
            recent_messages_to_skip=2,
        )
        ids = [item["id"] for item in results]
        self.assertIn("m6", ids)
        self.assertNotIn("m1", ids)

    def test_recent_messages_are_not_duplicated_as_historical_context(self):
        results = retrieve_historical_messages(
            self.history,
            "sidebar typography",
        )
        self.assertEqual(results, [])

    def test_empty_or_generic_query_returns_no_history(self):
        self.assertEqual(
            retrieve_historical_messages(self.history, "what happened?"),
            [],
        )

    def test_result_budget_is_enforced(self):
        long_history = [
            {
                "id": f"m{index}",
                "sequence_number": index,
                "role": "user",
                "content": ("python buzzer gpio " * 100),
            }
            for index in range(1, 20)
        ]
        results = retrieve_historical_messages(
            long_history,
            "python buzzer gpio",
            token_budget=100,
            recent_messages_to_skip=2,
        )
        self.assertLessEqual(len(results), 1)
        self.assertTrue(all(item["id"] for item in results))


if __name__ == "__main__":
    unittest.main()
