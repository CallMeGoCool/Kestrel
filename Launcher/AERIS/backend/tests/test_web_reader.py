"""Tests for bounded and safe webpage reading."""

import unittest
from unittest.mock import patch

from app.services import web_reader


class _Headers(dict):
    def get_content_type(self):
        return self.get("Content-Type", "text/html").split(";", 1)[0]


class _Response:
    def __init__(self, body, url="https://example.com/article"):
        self.body = body
        self.headers = _Headers({"Content-Type": "text/html; charset=utf-8"})
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.body[:size]

    def geturl(self):
        return self.url


class _Opener:
    def __init__(self, response):
        self.response = response

    def open(self, request, timeout=0):
        return self.response


class WebReaderTests(unittest.TestCase):
    def test_rejects_localhost_and_private_ip_addresses(self):
        for url in (
            "http://localhost/",
            "http://127.0.0.1/",
            "http://10.0.0.5/",
            "http://192.168.1.10/",
            "file:///etc/passwd",
        ):
            with self.subTest(url=url):
                with self.assertRaises(web_reader.WebReaderError):
                    web_reader._validate_public_url(url)

    def test_rejects_urls_with_embedded_credentials(self):
        with self.assertRaises(web_reader.WebReaderError):
            web_reader._validate_public_url("https://user:password@example.com/")

    def test_rejects_domain_resolving_to_private_address(self):
        with patch.object(
            web_reader.socket,
            "getaddrinfo",
            return_value=[(0, 0, 0, "", ("192.168.0.10", 443))],
        ):
            with self.assertRaises(web_reader.WebReaderError):
                web_reader._validate_public_url("https://internal.example/")

    def test_extracts_title_description_and_readable_text(self):
        html = b"""
        <html><head><title>Example Article</title>
        <meta name="description" content="A short summary"></head>
        <body><nav>Navigation noise</nav><main><h1>Hello world</h1>
        <p>Readable <strong>article</strong> text.</p>
        <script>ignoreThisSecret()</script></main></body></html>
        """
        response = _Response(html)
        with patch.object(web_reader, "_validate_public_url", side_effect=lambda value: value):
            with patch.object(web_reader, "build_opener", return_value=_Opener(response)):
                result = web_reader.read_webpage("https://example.com/article")

        self.assertEqual(result["title"], "Example Article")
        self.assertEqual(result["description"], "A short summary")
        self.assertIn("Hello world", result["content"])
        self.assertIn("article text", result["content"])
        self.assertNotIn("Navigation noise", result["content"])
        self.assertNotIn("ignoreThisSecret", result["content"])

    def test_content_is_bounded_and_reports_truncation(self):
        html = ("<html><title>Long</title><body>" + ("word " * 500) + "</body></html>").encode()
        response = _Response(html)
        with patch.object(web_reader, "_validate_public_url", side_effect=lambda value: value):
            with patch.object(web_reader, "build_opener", return_value=_Opener(response)):
                result = web_reader.read_webpage("https://example.com/article", char_limit=500)

        self.assertLessEqual(len(result["content"]), 500)
        self.assertTrue(result["truncated"])

    def test_reader_api_is_registered(self):
        from app.main import app

        paths = app.openapi()["paths"]
        self.assertIn("/api/search/read", paths)
        self.assertIn("post", paths["/api/search/read"])


if __name__ == "__main__":
    unittest.main()
