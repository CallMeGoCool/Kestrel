
"""Tests for automatic conversation summarization."""

import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.chat.summaries import create_summary, get_summary
from app.chat.summary_segments import create_summary_segment, list_summary_segments
from app.chat.summarization import (
    should_summarize,
    select_messages_for_summary,
    build_summarization_prompt,
    validate_summary_output,
    generate_summary,
    summarize_conversation,
    summarize_conversation_hierarchical,
    SUMMARY_OUTPUT_TOKENS,
    SUMMARY_SAFETY_MARGIN,
)
from app.chat.context_manager import (
    calculate_input_budget,
    estimate_tokens,
)
from app.models.base import ChatChunk, ChatRequest, ModelProvider


class FakeProvider(ModelProvider):

    def __init__(self, chunks=None, error=None):
        self.chunks = chunks or []
        self.error = error
        self.request = None

    async def chat(self, request: ChatRequest):
        self.request = request

        if self.error:
            raise self.error

        for content in self.chunks:
            yield ChatChunk(content=content)

        yield ChatChunk(done=True)

    async def check_connection(self):
        return True


class SummarizationTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "test.sqlite3"

        initialize_database(self.db)

        with connect(self.db) as conn:
            conn.execute(
                """
                INSERT INTO conversations(id, title)
                VALUES ('c1', 'Test conversation')
                """
            )

    def tearDown(self):
        self.temp.cleanup()

    def create_history(self, count):
        """Create predictable alternating conversation messages."""

        history = []

        with connect(self.db) as conn:
            for index in range(1, count + 1):
                role = (
                    "user"
                    if index % 2 == 1
                    else "assistant"
                )

                message_id = f"m{index}"
                content = f"Message {index}"

                conn.execute(
                    """
                    INSERT INTO messages(
                        id,
                        conversation_id,
                        role,
                        content
                    )
                    VALUES (?, 'c1', ?, ?)
                    """,
                    (message_id, role, content),
                )

                history.append({
                    "id": message_id,
                    "conversation_id": "c1",
                    "role": role,
                    "content": content,
                })

        return history

    def test_below_threshold_does_not_trigger(self):
        history = [
            {
                "id": "m1",
                "role": "user",
                "content": "Hello",
            },
        ]

        result = should_summarize(
            history=history,
            context_length=4096,
            output_reserve=512,
            safety_margin=128,
        )

        self.assertFalse(result)

    def test_reaching_threshold_triggers_summarization(self):
        history = [
            {
                "id": "m1",
                "role": "user",
                "content": "A" * 4000,
            },
        ]

        result = should_summarize(
            history=history,
            context_length=2000,
            output_reserve=100,
            safety_margin=100,
        )

        self.assertTrue(result)

    def test_invalid_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            should_summarize(
                history=[],
                context_length=4096,
                threshold=0,
            )

        with self.assertRaises(ValueError):
            should_summarize(
                history=[],
                context_length=4096,
                threshold=1.1,
            )

    def test_recent_messages_are_preserved(self):
        history = self.create_history(10)

        selected, checkpoint = select_messages_for_summary(
            history,
        )

        self.assertEqual(len(selected), 4)
        self.assertEqual(checkpoint, "m4")

        self.assertEqual(
            [message["id"] for message in selected],
            ["m1", "m2", "m3", "m4"],
        )

    def test_insufficient_history_is_not_summarized(self):
        history = self.create_history(9)

        selected, checkpoint = select_messages_for_summary(
            history,
        )

        self.assertEqual(selected, [])
        self.assertIsNone(checkpoint)

    def test_initial_summary_uses_lightweight_mode(self):
        from app.chat.summarization import (
            select_summarization_mode,
            LIGHTWEIGHT_MODE,
        )

        self.assertEqual(
            select_summarization_mode(None),
            LIGHTWEIGHT_MODE,
        )

    def test_three_lightweight_updates_then_deep(self):
        from app.chat.summarization import (
            select_summarization_mode,
            build_summary_metadata,
            LIGHTWEIGHT_MODE,
            DEEP_MODE,
        )

        summary = None

        for _ in range(3):
            mode = select_summarization_mode(summary)

            self.assertEqual(mode, LIGHTWEIGHT_MODE)

            metadata = build_summary_metadata(
                summary=summary,
                model="test-model",
                mode=mode,
            )

            summary = {"metadata": metadata}

        self.assertEqual(
            select_summarization_mode(summary),
            DEEP_MODE,
        )

    def test_deep_consolidation_resets_lightweight_counter(self):
        from app.chat.summarization import (
            build_summary_metadata,
            DEEP_MODE,
        )

        summary = {
            "metadata": {
                "lightweight_updates_since_deep": 3,
                "deep_consolidations": 0,
                "total_updates": 3,
            }
        }

        metadata = build_summary_metadata(
            summary=summary,
            model="test-model",
            mode=DEEP_MODE,
        )

        self.assertEqual(
            metadata["lightweight_updates_since_deep"],
            0,
        )

        self.assertEqual(
            metadata["deep_consolidations"],
            1,
        )

        self.assertEqual(metadata["total_updates"], 4)

    def test_custom_metadata_is_preserved(self):
        from app.chat.summarization import (
            build_summary_metadata,
            LIGHTWEIGHT_MODE,
        )

        summary = {
            "metadata": {
                "custom_field": "preserve-me",
                "lightweight_updates_since_deep": 0,
            }
        }

        metadata = build_summary_metadata(
            summary=summary,
            model="test-model",
            mode=LIGHTWEIGHT_MODE,
        )

        self.assertEqual(
            metadata["custom_field"],
            "preserve-me",
        )

    def test_lightweight_and_deep_prompts_are_different(self):
        from app.chat.summarization import (
            build_summarization_prompt,
            LIGHTWEIGHT_MODE,
            DEEP_MODE,
        )

        messages = [
            {
                "role": "user",
                "content": "Build AERIS.",
            },
            {
                "role": "assistant",
                "content": "Let's build it.",
            },
        ]

        lightweight = build_summarization_prompt(
            messages,
            mode=LIGHTWEIGHT_MODE,
        )

        deep = build_summarization_prompt(
            messages,
            mode=DEEP_MODE,
        )

        self.assertNotEqual(
            lightweight[0]["content"],
            deep[0]["content"],
        )

        self.assertIn(
            "deep consolidation",
            deep[1]["content"].lower(),
        )
        
    def test_deep_prompt_includes_both_summary_layers(self):
        from app.chat.summarization import DEEP_MODE

        messages = [
            {
                "id": "m9",
                "role": "user",
                "content": "We decided to add background maintenance.",
            },
            {
                "id": "m10",
                "role": "assistant",
                "content": "The maintenance system will use safe-point yielding.",
            },
        ]

        prompt = build_summarization_prompt(
            messages,
            mode=DEEP_MODE,
            previous_summary="Previous deep summary: AERIS uses SQLite.",
            historical_summary="Recent lightweight summary: Background maintenance is being implemented.",
        )

        prompt_content = prompt[1]["content"]

        self.assertIn(
            "Previous deep summary: AERIS uses SQLite.",
            prompt_content,
        )

        self.assertIn(
            "Recent lightweight summary: Background maintenance is being implemented.",
            prompt_content,
        )

        self.assertIn(
            "We decided to add background maintenance.",
            prompt_content,
        )

        self.assertIn(
            "safe-point yielding",
            prompt_content,
        )

    async def test_lightweight_generation_disables_thinking(self):
        provider = FakeProvider(
            chunks=["Lightweight summary."]
        )

        await generate_summary(
            provider=provider,
            model="test-model",
            messages=[
                {"role": "user", "content": "Test"},
            ],
            context_length=4096,
            think=False,
        )

        self.assertFalse(provider.request.think)

    async def test_deep_generation_enables_thinking(self):
        provider = FakeProvider(
            chunks=["Deep consolidated summary."]
        )

        await generate_summary(
            provider=provider,
            model="test-model",
            messages=[
                {"role": "user", "content": "Test"},
            ],
            context_length=4096,
            think=True,
        )

        self.assertTrue(provider.request.think)

    async def test_initial_summary_records_lightweight_metadata(self):
        history = self.create_history(10)

        provider = FakeProvider(
            chunks=["Initial summary."]
        )

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertFalse(provider.request.think)

        self.assertEqual(
            result["metadata"]["last_mode"],
            "lightweight",
        )

        self.assertEqual(
            result["metadata"]["lightweight_updates_since_deep"],
            1,
        )

    async def test_deep_mode_updates_metadata_after_success(self):
        history = self.create_history(14)

        create_summary(
            conversation_id="c1",
            content="Previous summary.",
            through_message_id="m4",
            metadata={
                "lightweight_updates_since_deep": 3,
                "deep_consolidations": 0,
                "total_updates": 3,
            },
            path=self.db,
        )

        provider = FakeProvider(
            chunks=["Deep consolidated summary."]
        )

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertTrue(provider.request.think)

        self.assertEqual(
            result["metadata"]["last_mode"],
            "deep",
        )

        self.assertEqual(
            result["metadata"]["lightweight_updates_since_deep"],
            0,
        )

        self.assertEqual(
            result["metadata"]["deep_consolidations"],
            1,
        )

    async def test_failed_deep_generation_does_not_reset_counter(self):
        history = self.create_history(14)

        create_summary(
            conversation_id="c1",
            content="Previous valid summary.",
            through_message_id="m4",
            metadata={
                "lightweight_updates_since_deep": 3,
                "deep_consolidations": 0,
                "total_updates": 3,
            },
            path=self.db,
        )

        provider = FakeProvider(
            error=RuntimeError("Model unavailable"),
        )

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertTrue(provider.request.think)

        self.assertEqual(
            result["content"],
            "Previous valid summary.",
        )

        self.assertEqual(
            result["metadata"]["lightweight_updates_since_deep"],
            3,
        )

        self.assertEqual(
            result["through_message_id"],
            "m4",
        )

    def test_incomplete_exchange_is_not_summarized(self):
        history = self.create_history(11)

        # The first five messages contain an incomplete exchange:
        # the fifth message is a user message.
        selected, checkpoint = select_messages_for_summary(
            history,
        )

        self.assertEqual(len(selected), 4)
        self.assertEqual(checkpoint, "m4")

        self.assertEqual(
            selected[-1]["role"],
            "assistant",
        )

    def test_incremental_selection_skips_summarized_messages(self):
        history = self.create_history(14)

        summary = {
            "content": "Previous summary.",
            "through_message_id": "m4",
        }

        selected, checkpoint = select_messages_for_summary(
            history,
            summary=summary,
        )

        self.assertEqual(len(selected), 4)
        self.assertEqual(checkpoint, "m8")

        self.assertEqual(
            [message["id"] for message in selected],
            ["m5", "m6", "m7", "m8"],
        )

    def test_messages_without_ids_are_ignored(self):
        history = [
            {
                "role": "user",
                "content": "Message without ID",
            },
        ]

        selected, checkpoint = select_messages_for_summary(
            history,
        )

        self.assertEqual(selected, [])
        self.assertIsNone(checkpoint)

    def test_missing_checkpoint_is_rejected(self):
        history = [
            {
                "id": "m1",
                "role": "user",
                "content": "Hello",
            },
        ]

        summary = {
            "content": "Previous summary.",
            "through_message_id": "missing",
        }

        with self.assertRaises(ValueError):
            select_messages_for_summary(
                history,
                summary=summary,
            )

    def test_build_initial_summarization_prompt(self):
        messages = [
            {
                "id": "m1",
                "role": "user",
                "content": "I am building AERIS.",
            },
            {
                "id": "m2",
                "role": "assistant",
                "content": "Let's plan it.",
            },
        ]

        prompt = build_summarization_prompt(messages)

        self.assertEqual(len(prompt), 2)
        self.assertEqual(prompt[0]["role"], "system")
        self.assertEqual(prompt[1]["role"], "user")

        self.assertIn(
            "I am building AERIS.",
            prompt[1]["content"],
        )

    def test_build_incremental_summarization_prompt(self):
        messages = [
            {
                "id": "m3",
                "role": "user",
                "content": "Add automatic summarization.",
            },
        ]

        prompt = build_summarization_prompt(
            messages,
            previous_summary="The user is building AERIS.",
        )

        self.assertIn(
            "The user is building AERIS.",
            prompt[1]["content"],
        )

        self.assertIn(
            "Add automatic summarization.",
            prompt[1]["content"],
        )

    def test_empty_prompt_messages_are_rejected(self):
        with self.assertRaises(ValueError):
            build_summarization_prompt([])

    def test_summary_output_is_validated(self):
        self.assertEqual(
            validate_summary_output("  Valid summary  "),
            "Valid summary",
        )

    def test_empty_summary_output_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_summary_output("   ")

    def test_oversized_summary_output_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_summary_output("A" * 20_001)
            
    def test_selection_respects_summarizer_input_budget(self):
        history = []

        for i in range(20):
            history.append({
                "id": f"m{i}",
                "role": "user" if i % 2 == 0 else "assistant",
                "content": f"Message {i}. " + ("Important context. " * 200),
            })

        context_length = 8192
        input_budget = calculate_input_budget(
            context_length,
            SUMMARY_OUTPUT_TOKENS,
            SUMMARY_SAFETY_MARGIN,
        )

        selected, checkpoint = select_messages_for_summary(
            history=history,
            context_length=context_length,
        )

        self.assertIsNotNone(checkpoint)
        self.assertLess(len(selected), 14)
        self.assertEqual(selected[-1]["role"], "assistant")

        prompt = build_summarization_prompt(selected)

        self.assertLessEqual(
            estimate_tokens(prompt),
            input_budget,
        )    
        
    def test_oversized_first_exchange_is_not_skipped(self):
        history = [
            {
                "id": "m1",
                "role": "user",
                "content": "Very large message. " * 20_000,
            },
            {
                "id": "m2",
                "role": "assistant",
                "content": "Response.",
            },
        ]

        selected, checkpoint = select_messages_for_summary(
            history=history,
            context_length=2048,
            recent_messages=1,
            minimum_messages=2,
        )

        self.assertEqual(selected, [])
        self.assertIsNone(checkpoint)    
    

    async def test_generate_summary_collects_chunks(self):
        provider = FakeProvider(
            chunks=["The user is ", "building AERIS."]
        )

        result = await generate_summary(
            provider=provider,
            model="test-model",
            messages=[
                {"role": "user", "content": "Test"},
            ],
            context_length=4096,
        )

        self.assertEqual(
            result,
            "The user is building AERIS.",
        )

        self.assertIsNotNone(provider.request)
        self.assertEqual(provider.request.model, "test-model")
        self.assertTrue(provider.request.stream)

    async def test_generate_summary_failure_is_propagated(self):
        provider = FakeProvider(
            error=RuntimeError("Model unavailable"),
        )

        with self.assertRaises(RuntimeError):
            await generate_summary(
                provider=provider,
                model="test-model",
                messages=[
                    {"role": "user", "content": "Test"},
                ],
                context_length=4096,
            )

    async def test_successful_initial_summarization(self):
        history = self.create_history(10)

        provider = FakeProvider(
            chunks=["The conversation covers project planning."]
        )

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertIsNotNone(result)
        self.assertEqual(
            result["content"],
            "The conversation covers project planning.",
        )
        self.assertEqual(result["through_message_id"], "m4")

        stored = get_summary("c1", path=self.db)

        self.assertEqual(
            stored["through_message_id"],
            "m4",
        )

    async def test_incremental_summarization_advances_checkpoint(self):
        history = self.create_history(14)

        create_summary(
            "c1",
            "Previous conversation summary.",
            "m4",
            path=self.db,
        )

        provider = FakeProvider(
            chunks=["Updated conversation summary."]
        )

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertEqual(
            result["content"],
            "Updated conversation summary.",
        )
        self.assertEqual(result["through_message_id"], "m8")

        self.assertIn(
            "Previous conversation summary.",
            provider.request.messages[1]["content"],
        )

        self.assertIn(
            "Message 5",
            provider.request.messages[1]["content"],
        )

        self.assertNotIn(
            "Message 4",
            provider.request.messages[1]["content"],
        )

    async def test_generation_failure_preserves_existing_summary(self):
        history = self.create_history(14)

        create_summary(
            "c1",
            "Previous valid summary.",
            "m4",
            path=self.db,
        )

        provider = FakeProvider(
            error=RuntimeError("Model unavailable"),
        )

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertEqual(
            result["content"],
            "Previous valid summary.",
        )
        self.assertEqual(result["through_message_id"], "m4")

        stored = get_summary("c1", path=self.db)

        self.assertEqual(
            stored["content"],
            "Previous valid summary.",
        )
        self.assertEqual(stored["through_message_id"], "m4")

    async def test_empty_generation_preserves_existing_summary(self):
        history = self.create_history(14)

        create_summary(
            "c1",
            "Previous valid summary.",
            "m4",
            path=self.db,
        )

        provider = FakeProvider()

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertEqual(
            result["content"],
            "Previous valid summary.",
        )
        self.assertEqual(result["through_message_id"], "m4")

    async def test_insufficient_history_does_not_call_provider(self):
        history = self.create_history(6)
        provider = FakeProvider(chunks=["Unexpected summary"])

        result = await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertIsNone(result)
        self.assertIsNone(provider.request)

    async def test_original_messages_remain_unchanged(self):
        history = self.create_history(10)

        provider = FakeProvider(
            chunks=["Conversation summary."]
        )

        original = [
            (message["id"], message["content"])
            for message in history
        ]

        await summarize_conversation(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        with connect(self.db) as conn:
            rows = conn.execute(
                """
                SELECT id, content
                FROM messages
                WHERE conversation_id = 'c1'
                ORDER BY rowid
                """
            ).fetchall()

        stored = [
            (row["id"], row["content"])
            for row in rows
        ]

        self.assertEqual(stored, original)


    async def test_hierarchical_quick_summaries_are_independent_segments(self):
        history = self.create_history(14)
        for index, message in enumerate(history, start=1):
            message["sequence_number"] = index

        first_provider = FakeProvider(chunks=["First independent quick batch."])
        first = await summarize_conversation_hierarchical(
            conversation_id="c1",
            history=history[:10],
            provider=first_provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )
        self.assertEqual(first["tier"], "quick")
        self.assertFalse(first_provider.request.think)

        second_provider = FakeProvider(chunks=["Second independent quick batch."])
        second = await summarize_conversation_hierarchical(
            conversation_id="c1",
            history=history,
            provider=second_provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )
        self.assertEqual(second["tier"], "quick")
        self.assertNotEqual(first["id"], second["id"])
        self.assertNotIn(
            "First independent quick batch.",
            second_provider.request.messages[-1]["content"],
        )
        active = list_summary_segments("c1", path=self.db)
        self.assertEqual([item["id"] for item in active], [first["id"], second["id"]])

    async def test_hierarchical_deep_summary_consolidates_quick_batch_without_thinking(self):
        history = self.create_history(20)
        for index, message in enumerate(history, start=1):
            message["sequence_number"] = index

        quick_segments = []
        for start in (1, 5, 9, 13):
            end = start + 3
            quick_segments.append(
                create_summary_segment(
                    "c1",
                    f"Quick facts for messages {start}-{end}.",
                    start,
                    f"m{end}",
                    tier="quick",
                    path=self.db,
                )
            )

        provider = FakeProvider(chunks=["Consolidated facts from all four batches."])
        deep = await summarize_conversation_hierarchical(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertEqual(deep["tier"], "deep")
        self.assertFalse(provider.request.think)
        self.assertEqual(provider.request.options["num_predict"], 1024)
        self.assertEqual(deep["first_sequence"], 1)
        self.assertEqual(deep["through_sequence"], 16)
        self.assertEqual(deep["metadata"]["consolidated_quick_segments"], 4)
        prompt = provider.request.messages[-1]["content"]
        for start in (1, 5, 9, 13):
            self.assertIn(f"messages {start}–{start + 3}", prompt)

        active = list_summary_segments("c1", path=self.db)
        self.assertEqual([item["id"] for item in active], [deep["id"]])
        archived = {
            item["id"]: item
            for item in list_summary_segments(
                "c1",
                include_superseded=True,
                path=self.db,
            )
        }
        self.assertEqual(len(archived), 5)
        self.assertTrue(all(archived[item["id"]]["superseded"] for item in quick_segments))

        with connect(self.db) as conn:
            source_count = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = 'c1'"
            ).fetchone()[0]
        self.assertEqual(source_count, 20)



    async def test_token_pressure_compacts_older_turns_but_keeps_latest_exchange(self):
        history = self.create_history(6)
        for index, message in enumerate(history, start=1):
            message["sequence_number"] = index
            message["content"] = f"Turn {index}. " + ("important detail " * 50)

        provider = FakeProvider(chunks=["Compressed first four turns."])
        segment = await summarize_conversation_hierarchical(
            conversation_id="c1",
            history=history,
            provider=provider,
            model="test-model",
            context_length=4096,
            path=self.db,
        )

        self.assertEqual(segment["tier"], "quick")
        self.assertEqual(segment["first_sequence"], 1)
        self.assertEqual(segment["through_sequence"], 4)
        prompt = provider.request.messages[-1]["content"]
        self.assertIn("Turn 1.", prompt)
        self.assertIn("Turn 4.", prompt)
        self.assertNotIn("Turn 5.", prompt)
        self.assertNotIn("Turn 6.", prompt)



if __name__ == "__main__":
    unittest.main()
