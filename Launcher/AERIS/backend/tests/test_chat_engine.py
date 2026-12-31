
"""Tests for the AERIS chat engine."""

import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from pathlib import Path

from app.database import initialize_database
from app.chat.engine import stream_chat, _obvious_no_search_request, _obvious_search_request, _is_current_time_request, _extract_weather_location, _runtime_time_context, _explicitly_disables_web, _attachment_evidence_instructions, _validated_attachment_selections, _RICH_CONTENT_GUIDANCE
from app.chat.conversations import (
    add_message,
    create_conversation,
    get_messages,
)
from app.chat.profiles import create_profile
from app.models.base import (
    ChatChunk,
    ModelProvider,
)



class FakeProvider(ModelProvider):
    """Simulated model provider for testing."""

    def __init__(self, chunks=None, context_length=None):
        self.chunks = chunks or [
            ChatChunk(content="Hello "),
            ChatChunk(content="from AERIS!"),
            ChatChunk(done=True, finish_reason="stop"),
        ]
        self.context_length = context_length
        self.request = None
        self.context_lookup_model = None

    async def get_context_length(self, model):
        self.context_lookup_model = model
        return self.context_length

    async def chat(self, request):
        self.request = request

        for chunk in self.chunks:
            yield chunk

    async def check_connection(self):
        return True

class ScriptedProvider(FakeProvider):
    """Provider that returns a different response for each request."""

    def __init__(self, responses, context_length=2048):
        super().__init__(context_length=context_length)
        self.responses = responses
        self.requests = []

    async def chat(self, request):
        self.request = request
        self.requests.append(request)

        index = len(self.requests) - 1
        response = self.responses[index]

        if isinstance(response, Exception):
            raise response

        for chunk in response:
            yield chunk


class ChatEngineTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"

        initialize_database(self.db_path)

        self.conversation = create_conversation(
            title="Engine test",
            model="test-model",
            path=self.db_path,
        )

        self.conversation_id = self.conversation["id"]

    def tearDown(self):
        self.temp_dir.cleanup()
        
 
    def add_long_history(self, count=20):
        """Create enough conversation history to trigger summarization."""

        messages = []

        for i in range(count):
            role = "user" if i % 2 == 0 else "assistant"

            message = add_message(
                conversation_id=self.conversation_id,
                role=role,
                content=(
                    f"Historical message {i}. "
                    + ("Important historical context. " * 5)
                ),
                path=self.db_path,
            )

            messages.append(message)

        return messages


    async def test_current_time_is_answered_from_runtime_clock_without_model_generation(self):
        provider = FakeProvider(context_length=2048)
        chunks = []
        async for chunk in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Can u tell me the time currently?",
            provider=provider,
            path=self.db_path,
        ):
            chunks.append(chunk)
        self.assertEqual(len(chunks), 1)
        self.assertTrue(chunks[0].done)
        self.assertRegex(chunks[0].content, r"\*\*\d{2}:\d{2} [AP]M\*\*")
        self.assertIsNone(provider.request)
        saved = get_messages(self.conversation_id, path=self.db_path)
        self.assertEqual(saved[-1]["content"], chunks[0].content)

    async def test_weather_lookup_does_not_fall_through_to_uninitialised_search_response(self):
        provider = FakeProvider(context_length=2048)
        weather = {
            "location": "Kirathoor, Tamil Nadu, India",
            "timezone": "Asia/Kolkata",
            "current_time": "27/12/2026, 12:20 AM",
            "current": {"temperature_c": 25, "conditions": "Clear sky"},
            "forecast": [],
            "source_url": "https://api.open-meteo.com/v1/forecast?test=1",
        }
        with patch("app.chat.engine.get_setting", return_value={"web_search": True}):
            with patch("app.chat.engine.lookup_weather", return_value=weather):
                with patch("app.chat.engine.perform_web_search", new=AsyncMock()) as search_mock:
                    async for _ in stream_chat(
                        conversation_id=self.conversation_id,
                        user_content="What's the weather currently in Kirathoor, Kanyakumari district, Tamil Nadu?",
                        provider=provider,
                        web_search=True,
                        path=self.db_path,
                    ):
                        pass
        search_mock.assert_not_awaited()
        self.assertIn("LIVE LOCATION-SPECIFIC WEATHER", provider.request.messages[-1]["content"])
        saved = get_messages(self.conversation_id, path=self.db_path)
        assistant = next(item for item in reversed(saved) if item["role"] == "assistant")
        self.assertEqual(assistant["metadata"]["sources"][0]["title"], "Open-Meteo weather for Kirathoor, Tamil Nadu, India")

    async def test_web_search_sources_are_added_to_model_context_and_message_metadata(self):
        provider = FakeProvider(context_length=2048)
        search_result = {
            "provider": "tavily",
            "query": "latest battery research",
            "intent": "web",
            "count": 1,
            "results": [{
                "title": "Battery research update",
                "url": "https://example.com/battery",
                "snippet": "A new battery research result.",
            }],
        }

        with patch("app.chat.engine.get_setting", return_value={"web_search": True}):
            with patch(
                "app.chat.engine.perform_web_search",
                new=AsyncMock(return_value=search_result),
            ):
                async for _ in stream_chat(
                    conversation_id=self.conversation_id,
                    user_content="Find the latest battery research.",
                    provider=provider,
                    web_search=True,
                    path=self.db_path,
                ):
                    pass

        self.assertIn(
            "cite factual claims inline with [1], [2]",
            provider.request.messages[-1]["content"],
        )
        saved = get_messages(self.conversation_id, path=self.db_path)
        assistant = next(item for item in reversed(saved) if item["role"] == "assistant")
        self.assertEqual(
            assistant["metadata"]["sources"][0]["url"],
            "https://example.com/battery",
        )

    async def test_explicit_no_web_instruction_overrides_enabled_web_toggle(self):
        provider = FakeProvider(context_length=2048)
        with patch("app.chat.engine.get_setting", return_value={"web_search": True}):
            with patch("app.chat.engine.perform_web_search", new=AsyncMock()) as search_mock:
                async for _ in stream_chat(
                    conversation_id=self.conversation_id,
                    user_content="Tell me about Ananya, but don't use the web for this answer.",
                    provider=provider,
                    web_search=True,
                    path=self.db_path,
                ):
                    pass
        search_mock.assert_not_awaited()
        self.assertIn("CURRENT RUNTIME DATE AND TIME", provider.request.messages[0]["content"])

    async def test_explicit_url_is_read_without_general_search(self):
        provider = FakeProvider(context_length=2048)
        page = {
            "url": "https://example.com/chip-design",
            "title": "Chip Design",
            "description": "An overview of chip design.",
            "content": "The supplied page explains architecture, logic design, and physical layout.",
            "truncated": False,
        }
        with patch("app.chat.engine.get_setting", return_value={"web_search": True}):
            with patch("app.chat.engine.read_webpage", return_value=page):
                with patch("app.chat.engine.perform_web_search", new=AsyncMock()) as search_mock:
                    async for _ in stream_chat(
                        conversation_id=self.conversation_id,
                        user_content="Please explain this page: https://example.com/chip-design",
                        provider=provider,
                        web_search=True,
                        path=self.db_path,
                    ):
                        pass
        search_mock.assert_not_awaited()
        self.assertIn("architecture, logic design, and physical layout", provider.request.messages[-1]["content"])
        saved = get_messages(self.conversation_id, path=self.db_path)
        assistant = next(item for item in reversed(saved) if item["role"] == "assistant")
        self.assertEqual(assistant["metadata"]["sources"][0]["url"], page["url"])

    async def test_local_model_can_choose_no_search_for_stable_general_question(self):
        provider = ScriptedProvider(
            responses=[
                [ChatChunk(content="A concise local answer."), ChatChunk(done=True)],
            ],
            context_length=2048,
        )
        with patch("app.chat.engine.get_setting", return_value={"web_search": True}):
            with patch("app.chat.engine.perform_web_search", new=AsyncMock()) as search_mock:
                async for _ in stream_chat(
                    conversation_id=self.conversation_id,
                    user_content="What do you know about chip design?",
                    provider=provider,
                    web_search=True,
                    path=self.db_path,
                ):
                    pass
        search_mock.assert_not_awaited()
        self.assertEqual(len(provider.requests), 1)
        self.assertEqual(provider.requests[-1].messages[-1]["content"], "What do you know about chip design?")

    async def test_chat_enqueues_background_maintenance_after_response(self):
        from app.chat.summaries import get_summary
        from app.memory.jobs import list_maintenance_jobs

        self.add_long_history()
        provider = FakeProvider(context_length=2048)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Continue our discussion.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        # Only the normal chat generation runs in the active chat request.
        self.assertEqual(provider.request.model, "test-model")
        self.assertIsNone(get_summary(self.conversation_id, path=self.db_path))

        jobs = list_maintenance_jobs(
            conversation_id=self.conversation_id,
            status="pending",
            path=self.db_path,
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["job_type"], "conversation_maintenance")

    async def test_background_summarization_failure_does_not_undo_chat(self):
        from app.chat.conversations import get_messages
        from app.memory.jobs import (
            claim_next_maintenance_job,
            fail_maintenance_job,
            list_maintenance_jobs,
        )
        from app.memory.maintenance import process_conversation_maintenance_job

        self.add_long_history()
        chat_provider = FakeProvider(context_length=2048)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Please continue.",
            provider=chat_provider,
            path=self.db_path,
        ):
            pass

        job = claim_next_maintenance_job(path=self.db_path)
        self.assertIsNotNone(job)

        class FailingMaintenanceProvider(FakeProvider):
            async def chat(self, request):
                self.request = request
                raise RuntimeError("Summarization model unavailable")
                yield

        maintenance_provider = FailingMaintenanceProvider(
            context_length=4096
        )

        with self.assertRaises(RuntimeError):
            await process_conversation_maintenance_job(
                job,
                maintenance_provider,
                path=self.db_path,
            )

        fail_maintenance_job(
            job["id"],
            "Summarization model unavailable",
            retry_delay_seconds=1,
            path=self.db_path,
        )

        messages = get_messages(
            self.conversation_id,
            path=self.db_path,
        )
        self.assertEqual(messages[-1]["role"], "assistant")
        self.assertEqual(messages[-1]["content"], "Hello from AERIS!")

        pending = list_maintenance_jobs(
            conversation_id=self.conversation_id,
            status="pending",
            path=self.db_path,
        )
        self.assertEqual(len(pending), 1)

    async def test_background_summarization_updates_incrementally(self):
        from app.chat.summaries import get_summary
        from app.memory.jobs import (
            claim_next_maintenance_job,
            complete_maintenance_job,
        )
        from app.memory.maintenance import process_conversation_maintenance_job

        chat_provider = FakeProvider(context_length=2048)
        self.add_long_history()

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="First new discussion.",
            provider=chat_provider,
            path=self.db_path,
        ):
            pass

        first_job = claim_next_maintenance_job(path=self.db_path)
        first_maintenance_provider = ScriptedProvider(
            responses=[
                [
                    ChatChunk(content="Initial conversation summary."),
                    ChatChunk(done=True),
                ],
                [
                    ChatChunk(content='{"candidates": []}'),
                    ChatChunk(done=True),
                ],
            ],
            context_length=4096,
        )
        await process_conversation_maintenance_job(
            first_job,
            first_maintenance_provider,
            path=self.db_path,
        )
        complete_maintenance_job(first_job["id"], path=self.db_path)

        first_summary = get_summary(
            self.conversation_id,
            path=self.db_path,
            layer="lightweight",
        )
        self.assertIsNotNone(first_summary)

        for index in range(12):
            add_message(
                conversation_id=self.conversation_id,
                role="user" if index % 2 == 0 else "assistant",
                content=f"New historical message {index}. Additional context.",
                path=self.db_path,
            )

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Second new discussion.",
            provider=chat_provider,
            path=self.db_path,
        ):
            pass

        second_job = claim_next_maintenance_job(path=self.db_path)
        second_maintenance_provider = ScriptedProvider(
            responses=[
                [
                    ChatChunk(content="Updated conversation summary."),
                    ChatChunk(done=True),
                ],
                [
                    ChatChunk(content='{"candidates": []}'),
                    ChatChunk(done=True),
                ],
            ],
            context_length=4096,
        )
        await process_conversation_maintenance_job(
            second_job,
            second_maintenance_provider,
            path=self.db_path,
        )
        complete_maintenance_job(second_job["id"], path=self.db_path)

        second_summary = get_summary(
            self.conversation_id,
            path=self.db_path,
            layer="lightweight",
        )

        self.assertEqual(len(chat_provider.request.messages) > 0, True)
        self.assertEqual(
            second_summary["id"],
            first_summary["id"],
        )
        self.assertEqual(
            second_summary["content"],
            "Updated conversation summary.",
        )
        self.assertNotEqual(
            second_summary["through_message_id"],
            first_summary["through_message_id"],
        )

    async def test_stream_and_save_response(self):
        provider = FakeProvider()

        received = [
            chunk async for chunk in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Hello!",
                provider=provider,
                path=self.db_path,
            )
        ]

        self.assertEqual(len(received), 3)

        messages = get_messages(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(messages[1]["role"], "assistant")
        self.assertEqual(
            messages[1]["content"],
            "Hello from AERIS!",
        )

    async def test_default_assistant_preserves_native_model_system_prompt(self):
        profile = create_profile(
            name="Default",
            system_prompt="",
            settings={"preserve_model_system_prompt": True},
            is_default=True,
            path=self.db_path,
        )
        provider = FakeProvider(context_length=4096)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Tell me about yourself.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(profile["name"], "Default")
        self.assertTrue(provider.request.messages)
        self.assertFalse(
            any(message["role"] == "system" for message in provider.request.messages),
            "Default must not send a system-role message that overrides Ollama's Modelfile SYSTEM.",
        )
        self.assertIn(
            "CURRENT RUNTIME DATE AND TIME",
            provider.request.messages[-1]["content"],
        )
        self.assertIn(
            "CURRENT USER MESSAGE:",
            provider.request.messages[-1]["content"],
        )

    async def test_assistant_profile_is_loaded(self):
        profile = create_profile(
            name="Test assistant",
            system_prompt="You are a helpful test assistant.",
            path=self.db_path,
        )

        from app.chat.conversations import update_conversation

        update_conversation(
            self.conversation_id,
            assistant_profile_id=profile["id"],
            update_assistant=True,
            path=self.db_path,
        )

        provider = FakeProvider()

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.request.messages[0]["role"],
            "system",
        )

        self.assertTrue(
            provider.request.messages[0]["content"].startswith("You are a helpful test assistant.")
        )
        self.assertIn(
            "CURRENT RUNTIME DATE AND TIME",
            provider.request.messages[0]["content"],
        )

    async def test_missing_conversation(self):
        provider = FakeProvider()

        with self.assertRaises(LookupError):
            async for _ in stream_chat(
                conversation_id="invalid-id",
                user_content="Hello",
                provider=provider,
                path=self.db_path,
            ):
                pass

    async def test_missing_model(self):
        from app.chat.conversations import update_conversation

        update_conversation(
            self.conversation_id,
            model=None,
            update_model=True,
            path=self.db_path,
        )

        provider = FakeProvider()

        with self.assertRaises(ValueError):
            async for _ in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Hello",
                provider=provider,
                path=self.db_path,
            ):
                pass

    async def test_user_message_survives_generation_error(self):
        class FailingProvider(ModelProvider):

            async def chat(self, request):
                yield ChatChunk(content="Partial response")

                raise RuntimeError("Simulated failure")

            async def check_connection(self):
                return True

        provider = FailingProvider()

        with self.assertRaises(RuntimeError):
            async for _ in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Hello",
                provider=provider,
                path=self.db_path,
            ):
                pass

        messages = get_messages(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["role"], "user")


    async def test_model_context_length_is_discovered(self):
        provider = FakeProvider(context_length=8192)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test context discovery",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.context_lookup_model,
            "test-model",
        )
        self.assertEqual(
            provider.request.context_length,
            4096,
        )

    async def test_context_falls_back_when_metadata_unavailable(self):
        provider = FakeProvider(context_length=None)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test fallback",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.request.context_length,
            4096,
        )

    async def test_explicit_context_is_capped_by_model_limit(self):
        provider = FakeProvider(context_length=8192)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test explicit context",
            provider=provider,
            options={"num_ctx": 16384},
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.request.context_length,
            8192,
        )

    async def test_output_reservation_uses_num_predict(self):
        from app.chat.context_manager import estimate_tokens

        provider = FakeProvider(context_length=4096)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test output reservation",
            provider=provider,
            options={"num_predict": 2048},
            path=self.db_path,
        ):
            pass

        input_budget = (
            provider.request.context_length
            - 2048
            - 256
        )

        self.assertLessEqual(
            estimate_tokens(provider.request.messages),
            input_budget,
        )

    async def test_summary_checkpoint_excludes_old_history(self):
        from app.chat.summaries import create_summary

        old_message = add_message(
            conversation_id=self.conversation_id,
            role="user",
            content="This is old information that has been summarized.",
            path=self.db_path,
        )

        add_message(
            conversation_id=self.conversation_id,
            role="assistant",
            content="Acknowledged.",
            path=self.db_path,
        )

        create_summary(
            conversation_id=self.conversation_id,
            content="The user previously discussed old information.",
            through_message_id=old_message["id"],
            path=self.db_path,
        )

        provider = FakeProvider(context_length=4096)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Continue our discussion.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        sent_content = "\n".join(
            message["content"]
            for message in provider.request.messages
        )

        self.assertNotIn(
            "This is old information that has been summarized.",
            sent_content,
        )

        self.assertIn(
            "The user previously discussed old information.",
            sent_content,
        )

        self.assertIn(
            "Continue our discussion.",
            sent_content,
        )



class WebIntentRoutingTests(unittest.TestCase):
    def test_stable_educational_question_does_not_require_search(self):
        self.assertTrue(_obvious_no_search_request("What do you know about chip design?"))
        self.assertTrue(_obvious_no_search_request("Explain CMOS inverter operation."))
        self.assertFalse(_obvious_no_search_request("Explain the latest developments in chip design."))

    def test_weather_location_keeps_district_context(self):
        self.assertEqual(
            _extract_weather_location("What is the weather in Kollenkode, in Kanyakumari district?"),
            "Kollenkode, Kanyakumari district",
        )

    def test_explicit_no_web_instruction_is_respected(self):
        self.assertTrue(_explicitly_disables_web("Don't use the web for this answer."))

    def test_explicit_permission_to_look_online_triggers_search(self):
        self.assertTrue(_obvious_search_request("You may look into the net: what are the current reviews and box office earnings for this movie?"))
        self.assertTrue(_obvious_search_request("How much has the film earned so far?"))

    def test_current_time_question_is_not_a_web_search(self):
        self.assertTrue(_is_current_time_request("Can u tell me the time currently?"))
        self.assertFalse(_obvious_search_request("Can u tell me the time currently?"))

    def test_runtime_clock_uses_indian_display_formats(self):
        value = _runtime_time_context()
        self.assertIn("dd/mm/yyyy", value)
        self.assertIn("hh:mm AM/PM", value)

    def test_attached_file_analysis_requires_evidence_and_critical_review(self):
        value = _attachment_evidence_instructions()
        self.assertIn("Do not invent, assume", value)
        self.assertIn("filename and [Page N]", value)
        self.assertIn("genuinely critical review", value)
        self.assertIn("Do not use conversation memories", value)
        self.assertIn("When multiple files are attached, analyze them together", value)
        self.assertIn("without clear attribution.\n- Be direct", value)



class RichContentGuidanceTests(unittest.TestCase):
    def test_model_guidance_lists_supported_local_visual_blocks(self):
        for capability in ("mermaid", "venn", "timeline", "function", "calculator", "converter", "geometry"):
            with self.subTest(capability=capability):
                self.assertIn(capability, _RICH_CONTENT_GUIDANCE)
        self.assertIn("never emit HTML, JavaScript or raw SVG", _RICH_CONTENT_GUIDANCE)


class AttachmentSelectionValidationTests(unittest.TestCase):
    def test_accepts_selected_ranges_only_for_attached_files(self):
        selection = {
            "file_id": "upload-1",
            "selected_table_data": '{"type":"aeris.table-selection.v1","ranges":[{}]}',
        }
        self.assertEqual(
            _validated_attachment_selections([selection], ["upload-1"], persist_user_message=True),
            {"upload-1": selection["selected_table_data"]},
        )

    def test_rejects_selection_for_file_not_attached_to_this_message(self):
        selection = {"file_id": "other-file", "selected_table_data": "{}"}
        with self.assertRaisesRegex(ValueError, "attached to this message"):
            _validated_attachment_selections([selection], ["upload-1"], persist_user_message=True)

    def test_rejects_duplicate_selection_for_same_file(self):
        selection = {"file_id": "upload-1", "selected_table_data": "{}"}
        with self.assertRaisesRegex(ValueError, "Only one table selection"):
            _validated_attachment_selections([selection, selection], ["upload-1"], persist_user_message=True)

    def test_rejects_table_selection_during_retry(self):
        selection = {"file_id": "upload-1", "selected_table_data": "{}"}
        with self.assertRaisesRegex(ValueError, "new user message"):
            _validated_attachment_selections([selection], ["upload-1"], persist_user_message=False)

    def test_rejects_empty_or_oversized_selection_payload(self):
        for value in ("", " " , "x" * 8001):
            with self.subTest(value_length=len(value)):
                selection = {"file_id": "upload-1", "selected_table_data": value}
                with self.assertRaisesRegex(ValueError, "empty or exceeds"):
                    _validated_attachment_selections([selection], ["upload-1"], persist_user_message=True)

    def test_empty_selection_list_is_a_no_op(self):
        self.assertEqual(
            _validated_attachment_selections([], [], persist_user_message=True),
            {},
        )


class ExistingUserMessageRetryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "retry.sqlite3"
        initialize_database(self.db_path)
        self.conversation = create_conversation(
            title="Retry test", model="test-model", path=self.db_path
        )
        self.conversation_id = self.conversation["id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    async def test_retry_reuses_existing_user_message_without_duplicate(self):
        add_message(
            self.conversation_id, "user", "Keep this exact prompt", path=self.db_path
        )
        provider = FakeProvider(context_length=4096)
        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Keep this exact prompt",
            provider=provider,
            persist_user_message=False,
            path=self.db_path,
        ):
            pass
        messages = get_messages(self.conversation_id, path=self.db_path)
        self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
        self.assertEqual(messages[0]["content"], "Keep this exact prompt")



if __name__ == "__main__":
    unittest.main()
