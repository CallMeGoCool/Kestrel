import unittest

from app.api.comfyui import (
    _build_prompt_refinement_payload,
    _extract_prepared_prompt,
)


class ComfyUIPromptRefinementTests(unittest.TestCase):
    def test_request_disables_reasoning_and_bounds_output(self):
        payload = _build_prompt_refinement_payload("qwen3.5:latest", "A woman standing by a wall")
        self.assertFalse(payload["think"])
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["options"]["num_predict"], 320)
        self.assertEqual(payload["model"], "qwen3.5:latest")
        self.assertEqual(payload["messages"][-1]["content"], "A woman standing by a wall")

    def test_request_can_enable_thinking_explicitly(self):
        payload = _build_prompt_refinement_payload("qwen3.5:latest", "A city at dusk", think=True)
        self.assertTrue(payload["think"])

    def test_extracts_only_final_prompt_content(self):
        result = _extract_prepared_prompt({
            "message": {
                "thinking": "I should consider composition and lighting.",
                "content": "A cinematic evening portrait beside a textured wall.",
            }
        })
        self.assertEqual(result, "A cinematic evening portrait beside a textured wall.")

    def test_rejects_reasoning_only_response_with_actionable_error(self):
        with self.assertRaisesRegex(RuntimeError, "think=false"):
            _extract_prepared_prompt({
                "message": {"thinking": "I am reasoning.", "content": ""}
            })

    def test_rejects_empty_response(self):
        with self.assertRaisesRegex(RuntimeError, "empty prepared prompt"):
            _extract_prepared_prompt({"message": {"content": ""}})


if __name__ == "__main__":
    unittest.main()
