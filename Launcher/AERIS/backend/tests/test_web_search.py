"""Tests for the AERIS-local web search service."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import web_search


class WebSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_researchassistant_env_is_loaded_before_local_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            shared = Path(directory) / "shared.env"
            local = Path(directory) / "aeris.env"
            shared.write_text(
                "AERIS_TEST_SHARED_KEY = shared-value\\n"
                "AERIS_TEST_PROCESS_KEY = from-file\\n",
                encoding="utf-8",
            )
            local.write_text(
                "AERIS_TEST_SHARED_KEY = local-value\\n"
                "AERIS_TEST_LOCAL_KEY = local-only\\n",
                encoding="utf-8",
            )
            with patch.object(
                web_search,
                "_environment_file_paths",
                return_value=(shared, local),
            ):
                with patch.dict(os.environ, {"AERIS_TEST_PROCESS_KEY": "process-value"}):
                    web_search._load_env_files()
                    self.assertEqual(os.environ["AERIS_TEST_SHARED_KEY"], "shared-value")
                    self.assertEqual(os.environ["AERIS_TEST_PROCESS_KEY"], "process-value")
                    self.assertEqual(os.environ["AERIS_TEST_LOCAL_KEY"], "local-only")

    async def test_shared_env_path_points_to_researchassistant_project(self):
        shared_path = web_search._environment_file_paths()[0]
        self.assertEqual(
            shared_path.parts[-3:],
            ("ResearchAssistant", ".env")[-3:],
        ) if False else self.assertTrue(
            str(shared_path).endswith(
                str(Path("Projects") / "ResearchAssistant" / ".env")
            )
        )

    async def test_provider_status_never_exposes_credentials(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "do-not-return-this"}):
            status = web_search.provider_status()
        self.assertTrue(next(p for p in status["providers"] if p["id"] == "tavily")["configured"])
        self.assertNotIn("do-not-return-this", repr(status))
        self.assertNotIn("TAVILY_API_KEY", repr(status))

    async def test_general_search_falls_back_to_next_configured_provider(self):
        def unavailable(query, limit):
            raise web_search.SearchServiceError("not configured")

        def successful(query, limit):
            return [{
                "title": "Example",
                "url": "https://example.com",
                "snippet": "A useful result.",
            }]

        with patch.dict(
            web_search.PROVIDERS,
            {"tavily": unavailable, "exa": successful},
            clear=False,
        ):
            result = await web_search.search("test query")

        self.assertEqual(result["provider"], "exa")
        self.assertEqual(result["query"], "test query")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["url"], "https://example.com")

    async def test_academic_intent_tries_arxiv_first(self):
        calls = []

        def arxiv(query, limit):
            calls.append("arxiv")
            return [{
                "title": "Paper",
                "url": "https://arxiv.org/abs/1234.5678",
                "snippet": "Abstract.",
            }]

        with patch.dict(
            web_search.PROVIDERS,
            {"tavily": lambda query, limit: []},
            clear=False,
        ):
            with patch.object(web_search, "_arxiv", arxiv):
                result = await web_search.search("signal processing", intent="academic")

        self.assertEqual(calls, ["arxiv"])
        self.assertEqual(result["provider"], "arxiv")

    async def test_result_normalization_deduplicates_urls_and_rejects_non_http(self):
        results = web_search._clean_results([
            {"title": "First", "url": "https://example.com", "content": "A"},
            {"title": "Duplicate", "url": "https://example.com", "content": "B"},
            {"title": "Unsafe", "url": "javascript:alert(1)", "content": "C"},
        ], 10)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "First")

    async def test_firecrawl_nested_web_results_are_normalized(self):
        with patch.dict("os.environ", {"FIRECRAWL_API_KEY": "test-key"}):
            with patch.object(
                web_search,
                "_request_json",
                return_value={
                    "data": {
                        "web": [{
                            "title": "Firecrawl result",
                            "url": "https://example.com/firecrawl",
                            "description": "Search snippet.",
                        }]
                    }
                },
            ):
                results = web_search._firecrawl("test", 5)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Firecrawl result")
        self.assertEqual(results[0]["snippet"], "Search snippet.")

    async def test_langsearch_webpages_value_is_normalized(self):
        with patch.dict("os.environ", {"LANGSEARCH_API_KEY": "test-key"}):
            with patch.object(
                web_search,
                "_request_json",
                return_value={
                    "data": {
                        "webPages": {
                            "value": [{
                                "name": "LangSearch result",
                                "url": "https://example.com/langsearch",
                                "snippet": "Search summary.",
                            }]
                        }
                    }
                },
            ):
                results = web_search._langsearch("test", 5)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "LangSearch result")
        self.assertEqual(results[0]["snippet"], "Search summary.")

    async def test_search_api_is_registered(self):
        from app.main import app

        # FastAPI may defer included-router expansion until OpenAPI is built.
        paths = app.openapi()["paths"]
        self.assertIn("/api/search", paths)
        self.assertIn("get", paths["/api/search"])
        self.assertIn("post", paths["/api/search"])\n        self.assertIn("/api/search/providers", paths)\n        self.assertIn("get", paths["/api/search/providers"])

    async def test_empty_query_is_rejected(self):
        with self.assertRaises(ValueError):
            await web_search.search("   ")

    async def test_unknown_explicit_provider_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown search provider"):
            await web_search.search("test", provider="unknown")


if __name__ == "__main__":
    unittest.main()
