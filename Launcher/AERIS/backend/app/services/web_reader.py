"""Safe, bounded webpage retrieval for AERIS."""

from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
DEFAULT_CHAR_LIMIT = 12000
USER_AGENT = "AERIS-Local-Assistant/1.0"


class WebReaderError(RuntimeError):
    """Raised when a webpage cannot be safely retrieved or parsed."""


def _validate_public_url(url: str) -> str:
    """Reject non-web, credential-bearing, local and non-public destinations."""
    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme.lower() not in {"http", "https"}:
            raise WebReaderError("Only public HTTP and HTTPS webpages can be read.")
        if not parsed.hostname or parsed.username or parsed.password:
            raise WebReaderError("The webpage URL is invalid.")
        host = parsed.hostname.rstrip(".")
        if host.lower() in {"localhost", "localhost.localdomain"} or host.lower().endswith(".localhost"):
            raise WebReaderError("Local and private network addresses cannot be read.")
        try:
            addresses = {ipaddress.ip_address(host)}
        except ValueError:
            try:
                addresses = {
                    ipaddress.ip_address(item[4][0])
                    for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
                }
            except OSError as exc:
                raise WebReaderError("The webpage host could not be resolved.") from exc
        if not addresses or any(not address.is_global for address in addresses):
            raise WebReaderError("Local and private network addresses cannot be read.")
        return parsed.geturl()
    except ValueError as exc:
        raise WebReaderError("The webpage URL is invalid.") from exc


class _PublicRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_public_url(urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _ReadableHTML(HTMLParser):
    """Extract readable text while ignoring executable and layout-only markup."""

    IGNORED = {"script", "style", "noscript", "svg", "canvas", "nav", "footer", "header", "aside"}
    BLOCKS = {"p", "div", "section", "article", "main", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br", "tr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self.description = ""
        self._ignored_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attrs_dict = dict(attrs)
        if tag in self.IGNORED:
            self._ignored_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "meta" and attrs_dict.get("name", "").lower() in {"description", "og:description"}:
            self.description = attrs_dict.get("content", "").strip()
        if tag in self.BLOCKS and self._ignored_depth == 0:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.IGNORED and self._ignored_depth:
            self._ignored_depth -= 1
        if tag == "title":
            self._in_title = False
        if tag in self.BLOCKS and self._ignored_depth == 0:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._ignored_depth:
            return
        text = " ".join(data.split())
        if not text:
            return
        if self._in_title:
            self.title_parts.append(text)
        else:
            self.parts.append(text)


def read_webpage(url: str, *, char_limit: int = DEFAULT_CHAR_LIMIT, timeout: int = 15) -> dict[str, str | bool]:
    """Fetch one public webpage and return bounded, readable text."""
    safe_url = _validate_public_url(url)
    limit = max(500, min(int(char_limit), 30000))
    request = Request(
        safe_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
        },
    )
    opener = build_opener(_PublicRedirectHandler())
    try:
        with opener.open(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type().lower()
            if content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
                raise WebReaderError("This webpage returned an unsupported content type.")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            final_url = _validate_public_url(response.geturl())
    except WebReaderError:
        raise
    except HTTPError as exc:
        raise WebReaderError(f"The webpage returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise WebReaderError("The webpage could not be retrieved or timed out.") from exc

    if len(raw) > MAX_RESPONSE_BYTES:
        raise WebReaderError("The webpage is larger than the 2 MB reading limit.")
    decoded = raw.decode("utf-8", errors="replace")
    if content_type == "text/plain":
        title = final_url
        description = ""
        text = decoded
    else:
        parser = _ReadableHTML()
        parser.feed(decoded)
        title = " ".join(parser.title_parts).strip() or final_url
        description = parser.description
        text = " ".join(" ".join(parser.parts).split())

    if not text.strip():
        raise WebReaderError("No readable webpage text was found.")
    return {
        "url": final_url,
        "title": title[:500],
        "description": description[:1000],
        "content": text[:limit],
        "truncated": len(text) > limit,
    }
