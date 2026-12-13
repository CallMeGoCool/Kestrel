
import unittest
from unittest.mock import patch

from app.models.ollama import (
    OllamaError,
    list_models,
    show_model,
    get_model_registry,
)


class OllamaTests(unittest.TestCase):

    def test_list_models(self):
        """Installed models are discovered correctly."""

        fake_response = {
            "models": [
                {
                    "name": "test-model:latest",
                    "model": "test-model:latest",
                    "size": 12345,
                    "digest": "abc123",
                    "modified_at": "2026-01-01",
                    "details": {"family": "test"}
                }
            ]
        }

        with patch(
            "app.models.ollama._request",
            return_value=fake_response
        ):
            models = list_models()

        self.assertEqual(len(models), 1)
        self.assertEqual(models[0]["name"], "test-model:latest")
        self.assertEqual(models[0]["size"], 12345)

    def test_show_model(self):
        """Model metadata and capabilities are retrieved."""

        fake_response = {
            "capabilities": ["completion", "vision"],
            "details": {
                "family": "test",
                "parameter_size": "4B"
            },
            "model_info": {
                "general.architecture": "test_arch",
                "general.parameter_count": 4000000000,
                "general.size_label": "4B",
                "test_arch.context_length": 8192,
                "test_arch.block_count": 32,
                "test_arch.embedding_length": 2560
            }
        }

        with patch(
            "app.models.ollama._request",
            return_value=fake_response
        ):
            result = show_model("test-model:latest")

        self.assertEqual(
            result["capabilities"],
            ["completion", "vision"]
        )
        self.assertEqual(
            result["architecture"]["test_arch.context_length"],
            8192
        )

    def test_empty_model_name_rejected(self):
        """Empty model names are rejected."""

        with self.assertRaises(ValueError):
            show_model("")

    def test_ollama_connection_failure(self):
        """Connection failures are propagated."""

        with patch(
            "app.models.ollama._request",
            side_effect=OllamaError("Ollama unavailable")
        ):
            with self.assertRaises(OllamaError):
                list_models()

    def test_registry_continues_when_one_model_fails(self):
        """One metadata failure does not block other models."""

        fake_models = [
            {"name": "model-one"},
            {"name": "model-two"}
        ]

        def fake_show_model(name):
            if name == "model-two":
                raise OllamaError("Metadata unavailable")

            return {"name": name, "capabilities": ["completion"]}

        with patch(
            "app.models.ollama.list_models",
            return_value=fake_models
        ), patch(
            "app.models.ollama.show_model",
            side_effect=fake_show_model
        ):
            result = get_model_registry()

        self.assertEqual(result["model_count"], 2)

        self.assertIsNotNone(
            result["models"][0]["metadata"]
        )

        self.assertIsNotNone(
            result["models"][1]["metadata_error"]
        )


if __name__ == "__main__":
    unittest.main()
