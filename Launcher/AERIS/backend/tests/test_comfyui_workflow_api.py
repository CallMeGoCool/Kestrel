"""Route registration and safety tests for ComfyUI workflow and GPU APIs."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

class ComfyUIWorkflowRouteTests(unittest.TestCase):
    def test_workflow_and_gpu_routes_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/tools/comfyui/generate", paths)
        self.assertIn("/api/tools/comfyui/ai-edit", paths)
        self.assertIn("/api/tools/comfyui/chat-generate", paths)
        self.assertIn("/api/tools/comfyui/gpu-status", paths)
        self.assertIn("/api/tools/comfyui/gpu/retry-release", paths)
        self.assertIn("/api/tools/comfyui/jobs", paths)
        self.assertIn("/api/tools/comfyui/image", paths)
        self.assertIn("/api/tools/comfyui/session-settings", paths)
        self.assertIn("/api/tools/comfyui/manual-edits", paths)
        self.assertIn("/api/tools/comfyui/manual-edits/{image_id}", paths)
        self.assertIn("/api/tools/comfyui/manual-edits/{image_id}", paths)

    def test_image_studio_session_settings_merge_in_process_memory(self):
        import asyncio
        from app.api import comfyui
        comfyui._IMAGE_STUDIO_SESSION.clear()
        first = comfyui.ImageStudioSessionPatch(prompt="A glass house", width=896)
        second = comfyui.ImageStudioSessionPatch(lora_name="anatomy-detail.safetensors")
        asyncio.run(comfyui.update_image_studio_session(first))
        saved = asyncio.run(comfyui.update_image_studio_session(second))
        self.assertEqual(saved["prompt"], "A glass house")
        self.assertEqual(saved["width"], 896)
        self.assertEqual(saved["lora_name"], "anatomy-detail.safetensors")
        comfyui._IMAGE_STUDIO_SESSION.clear()

    def test_manual_edit_upload_is_stored_and_retrievable(self):
        import asyncio
        from starlette.requests import Request
        from app.api import comfyui

        png = bytes.fromhex("89504e470d0a1a0a") + b"test-payload"
        async def receive():
            return {"type": "http.request", "body": png, "more_body": False}

        with tempfile.TemporaryDirectory() as directory:
            with patch.object(comfyui, "_MANUAL_EDITS_DIR", Path(directory)):
                request = Request(
                    {"type": "http", "method": "POST", "headers": [(b"content-type", b"image/png")]},
                    receive,
                )
                saved = asyncio.run(comfyui.save_manual_edit(request))
                response = asyncio.run(comfyui.get_manual_edit(saved["id"]))
                self.assertEqual(response.body, png)
                self.assertEqual(response.media_type, "image/png")
                self.assertTrue((Path(directory) / saved["filename"]).is_file())

    def test_manual_edit_delete_removes_only_uuid_named_file(self):
        import asyncio
        from app.api import comfyui

        with tempfile.TemporaryDirectory() as directory:
            image_id = "12345678-1234-5678-1234-567812345678"
            image_path = Path(directory) / f"{image_id}.png"
            image_path.write_bytes(b"png")
            unrelated = Path(directory) / "keep.txt"
            unrelated.write_text("keep", encoding="utf-8")
            with patch.object(comfyui, "_MANUAL_EDITS_DIR", Path(directory)):
                result = asyncio.run(comfyui.delete_manual_edit(image_id))
                self.assertEqual(result, {"deleted": image_id})
                self.assertFalse(image_path.exists())
                self.assertTrue(unrelated.exists())

    def test_manual_edit_delete_rejects_invalid_id(self):
        import asyncio
        from app.api import comfyui
        with self.assertRaises(HTTPException) as error:
            asyncio.run(comfyui.delete_manual_edit("../outside"))
        self.assertEqual(error.exception.status_code, 404)

    def test_stop_is_rejected_while_gpu_is_owned_by_comfyui(self):
        import asyncio
        from app.api import comfyui
        with patch.object(comfyui.gpu_resources, "status", return_value={"owner": "comfyui"}), \
             patch.object(comfyui.manager, "status", new=AsyncMock(return_value={"status": "busy", "queue_running": 1})):
            with self.assertRaises(HTTPException) as error:
                asyncio.run(comfyui.stop_comfyui())
        self.assertEqual(error.exception.status_code, 409)

    def test_ai_edit_payload_accepts_png_and_builds_vision_request(self):
        import base64
        from app.api.comfyui import AIEditRequest, _decode_image_payload, _build_vision_edit_payload, _extract_vision_edit_prompt

        png = bytes.fromhex("89504e470d0a1a0a") + b"image-payload-content"
        payload = AIEditRequest(
            image_base64=base64.b64encode(png).decode("ascii"),
            image_mime_type="image/png",
            vision_model="qwen3.5:4b",
            prompt="Change the background to a beach.",
        )
        self.assertEqual(_decode_image_payload(payload), png)
        vision = _build_vision_edit_payload(
            payload.vision_model,
            payload.prompt,
            payload.image_base64,
            original_prompt="A cat and dog sleeping together by a sofa.",
            conversation_context="User: The first generation missed the cat.",
        )
        self.assertEqual(vision["model"], "qwen3.5:4b")
        self.assertEqual(vision["messages"][1]["images"], [payload.image_base64])
        self.assertIn("Original image-generation prompt", vision["messages"][1]["content"])
        self.assertIn("Original image-generation prompt:\nA cat and dog sleeping together by a sofa.", vision["messages"][1]["content"])
        self.assertIn("missed the cat", vision["messages"][1]["content"])
        self.assertIn("Current requested edit", vision["messages"][1]["content"])
        self.assertFalse(vision["think"])
        self.assertEqual(_extract_vision_edit_prompt({"message": {"content": "Keep subject, change background."}}), "Keep subject, change background.")

    def test_chat_image_intent_payload_includes_recent_context(self):
        from app.api.comfyui import _build_chat_image_intent_payload, _extract_chat_image_intent

        request = _build_chat_image_intent_payload(
            "qwen3.5:4b",
            "Can you generate an image of a cat and dog sleeping?",
            "User: We were discussing a suburban living room.",
        )
        self.assertEqual(request["model"], "qwen3.5:4b")
        self.assertFalse(request["think"])
        self.assertEqual(request["format"], "json")
        self.assertIn("suburban living room", request["messages"][1]["content"])
        self.assertIn("cat and dog sleeping", request["messages"][1]["content"])
        self.assertEqual(
            _extract_chat_image_intent({"message": {"content": '{"intent":"image","prompt":"A refined cat and dog scene."}'}}),
            {"intent": "image", "prompt": "A refined cat and dog scene."},
        )
        self.assertEqual(
            _extract_chat_image_intent({"message": {"content": '{"intent":"chat","prompt":""}'}}),
            {"intent": "chat", "prompt": ""},
        )


    def test_image_mode_does_not_start_comfyui_for_a_normal_chat_question(self):
        import asyncio
        from contextlib import ExitStack
        from app.api import comfyui

        class FakeSlot:
            async def __aenter__(self):
                return None
            async def __aexit__(self, exc_type, exc, tb):
                return False

        class FakeResponse:
            def raise_for_status(self):
                return None
            def json(self):
                return {"message": {"content": '{"intent":"chat","prompt":""}'}}

        class FakeClient:
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc, tb):
                return False
            async def post(self, *args, **kwargs):
                return FakeResponse()

        payload = comfyui.ChatImageRequest(
            conversation_id="conversation-123",
            prompt="Can you explain how diffusion models work?",
            refinement_model="qwen3.5:4b",
            conversation_context="We are discussing generative AI.",
        )
        with ExitStack() as stack:
            # These tests cover intent routing; the capability boundary has
            # dedicated enabled/disabled tests in test_capabilities.py.
            stack.enter_context(patch.object(comfyui, "_require_comfyui_enabled"))
            stack.enter_context(patch.object(comfyui, "get_conversation", return_value={"id": payload.conversation_id}))
            stack.enter_context(patch.object(comfyui.gpu_resources, "ollama_slot", return_value=FakeSlot()))
            stack.enter_context(patch.object(comfyui.httpx, "AsyncClient", return_value=FakeClient()))
            ensure = stack.enter_context(patch.object(comfyui, "_ensure_comfyui_ready", new=AsyncMock()))
            result = asyncio.run(comfyui.generate_image_from_chat(payload))

        self.assertEqual(result, {"intent": "chat"})
        ensure.assert_not_awaited()

    def test_image_mode_sends_qwen_refined_prompt_to_comfyui(self):
        import asyncio
        from contextlib import ExitStack
        from app.api import comfyui

        class FakeSlot:
            async def __aenter__(self):
                return None
            async def __aexit__(self, exc_type, exc, tb):
                return False

        class FakeResponse:
            def raise_for_status(self):
                return None
            def json(self):
                return {"message": {"content": '{"intent":"image","prompt":"A detailed cat and dog sleeping together beside a sofa."}'}}

        class FakeClient:
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc, tb):
                return False
            async def post(self, *args, **kwargs):
                return FakeResponse()

        payload = comfyui.ChatImageRequest(
            conversation_id="conversation-123",
            prompt="Generate a cat and dog sleeping together.",
            refinement_model="qwen3.5:4b",
        )
        catalog = {"architectures": {"flux2_klein_gguf": {
            "ready": True,
            "diffusion_models": ["flux-klein.gguf"],
            "text_encoders": ["qwen3.gguf"],
            "vaes": ["flux2-vae.safetensors"],
        }}}
        saved_user = {"id": "user-message", "role": "user", "content": payload.prompt}
        saved_assistant = {"id": "assistant-message", "role": "assistant", "content": "Here's the image."}
        with ExitStack() as stack:
            # These tests cover intent routing; the capability boundary has
            # dedicated enabled/disabled tests in test_capabilities.py.
            stack.enter_context(patch.object(comfyui, "_require_comfyui_enabled"))
            stack.enter_context(patch.object(comfyui, "get_conversation", return_value={"id": payload.conversation_id}))
            stack.enter_context(patch.object(comfyui.gpu_resources, "ollama_slot", return_value=FakeSlot()))
            stack.enter_context(patch.object(comfyui.httpx, "AsyncClient", return_value=FakeClient()))
            stack.enter_context(patch.object(comfyui, "_ensure_comfyui_ready", new=AsyncMock()))
            stack.enter_context(patch.object(comfyui, "_get_model_catalog", new=AsyncMock(return_value=catalog)))
            build = stack.enter_context(patch.object(comfyui, "build_flux2_klein_workflow", return_value={"graph": "prepared"}))
            stack.enter_context(patch.object(comfyui, "_enqueue_managed_workflow", new=AsyncMock(return_value={"id": "job-123", "status": "queued"})))
            stack.enter_context(patch.object(comfyui, "add_message", side_effect=[saved_user, saved_assistant]))
            result = asyncio.run(comfyui.generate_image_from_chat(payload))

        self.assertEqual(result["intent"], "image")
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(build.call_args.kwargs["prompt"], "A detailed cat and dog sleeping together beside a sofa.")

    def test_ai_edit_rejects_mismatched_image_mime(self):
        import base64
        from app.api.comfyui import AIEditRequest, _decode_image_payload
        png = bytes.fromhex("89504e470d0a1a0a") + b"image-payload-content"
        payload = AIEditRequest(
            image_base64=base64.b64encode(png).decode("ascii"),
            image_mime_type="image/jpeg",
            vision_model="qwen3.5:4b",
            prompt="Change the background.",
        )
        with self.assertRaises(HTTPException) as error:
            _decode_image_payload(payload)
        self.assertEqual(error.exception.status_code, 415)

    def test_ai_edit_requires_qwen35_and_vision_capability(self):
        from app.api.comfyui import _validate_vision_model
        _validate_vision_model("qwen3.5:4b", {"capabilities": ["completion", "vision"]})
        with self.assertRaises(HTTPException) as wrong_family:
            _validate_vision_model("llama3.2-vision", {"capabilities": ["vision"]})
        self.assertEqual(wrong_family.exception.status_code, 422)
        with self.assertRaises(HTTPException) as no_vision:
            _validate_vision_model("qwen3.5:4b", {"capabilities": ["completion"]})
        self.assertEqual(no_vision.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
