"""Web search + page extraction (Phase 8).

Providers:
- MockSearchProvider: deterministic, used in tests / offline demo.
- DuckDuckGoHtmlProvider: free, no API key, stdlib HTTP only. It reads the
  public HTML results page. It does NOT bypass authentication, CAPTCHAs or
  paywalls; if the service blocks/rate-limits, it fails honestly.
  Label: code path present, live behaviour depends on the remote service
  and is NOT verified in the offline test suite.

Fetched pages are untrusted data: text is extracted and scanned by the
injection guard, never executed.
"""
from __future__ import annotations

import ipaddress
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .guard import scan_untrusted_text

_USER_AGENT = "RIZSHAH/0.8 (personal desktop assistant; +local)"


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    source: str = ""

    def to_dict(self) -> dict:
        return {"title": self.title, "url": self.url,
                "snippet": self.snippet, "source": self.source}


class SearchUnavailableError(RuntimeError):
    pass


class MockSearchProvider:
    """Deterministic provider for tests and offline demonstration."""
    name = "mock"

    def __init__(self, results=None):
        self._results = results or []

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        return list(self._results)[:max_results]


def parse_duckduckgo_html(html: str, max_results: int = 5) -> list[SearchResult]:
    """Parse the public DuckDuckGo HTML results page (pure, testable)."""
    results: list[SearchResult] = []
    blocks = re.split(r'class="result[\s"]', html or "")
    for block in blocks[1:]:
        link = re.search(
            r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            block, re.S)
        if not link:
            continue
        url = link.group(1)
        # DDG wraps targets in /l/?uddg=<encoded>
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        if "uddg" in qs:
            url = qs["uddg"][0]
        title = _strip_tags(link.group(2))
        snip = re.search(r'class="result__snippet"[^>]*>(.*?)</a>',
                         block, re.S)
        snippet = _strip_tags(snip.group(1)) if snip else ""
        if title and url.startswith("http"):
            results.append(SearchResult(
                title=title, url=url, snippet=snippet,
                source=urllib.parse.urlparse(url).netloc))
        if len(results) >= max_results:
            break
    return results


def _strip_tags(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment or "")
    import html as _html
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


class DuckDuckGoHtmlProvider:
    """Free no-key search via stdlib HTTP. Honest failure on blocks."""
    name = "duckduckgo_html"

    def __init__(self, opener=None, timeout: float = 10.0):
        self._opener = opener or urllib.request.urlopen
        self.timeout = timeout

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not (query or "").strip():
            raise SearchUnavailableError("Empty search query.")
        url = ("https://html.duckduckgo.com/html/?q="
               + urllib.parse.quote_plus(query.strip()))
        request = urllib.request.Request(
            url, headers={"User-Agent": _USER_AGENT})
        try:
            with self._opener(request, timeout=self.timeout) as response:
                html = response.read(2_000_000).decode(
                    "utf-8", errors="replace")
        except Exception as exc:  # network/block/rate-limit: say so plainly
            raise SearchUnavailableError(
                f"Web search unavailable right now ({exc}). "
                "No results were invented.") from exc
        results = parse_duckduckgo_html(html, max_results)
        if not results:
            raise SearchUnavailableError(
                "Search returned no parseable results (the service may "
                "have blocked or changed its page). Nothing invented.")
        return results


# --------------------------------------------------------------------------
# Webpage text extraction
# --------------------------------------------------------------------------
class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "noscript", "svg", "nav", "footer",
             "header", "form", "button"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.parts: list[str] = []
        self.links: list[dict] = []
        self._skip_depth = 0
        self._in_title = False
        self._link_href = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "a":
            self._link_href = dict(attrs).get("href", "")
            self._link_text = []
        if tag in ("p", "br", "li", "h1", "h2", "h3", "div", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._link_href:
            text = " ".join(self._link_text).strip()
            if text and self._link_href.startswith("http"):
                self.links.append({"text": text, "url": self._link_href})
            self._link_href = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self.parts.append(text)
            if self._link_href is not None:
                self._link_text.append(text)


def extract_text_from_html(html: str) -> dict:
    parser = _TextExtractor()
    parser.feed(html or "")
    lines = []
    for chunk in "".join(
            p if p == "\n" else p + " " for p in parser.parts).splitlines():
        cleaned = re.sub(r"\s+", " ", chunk).strip()
        if cleaned:
            lines.append(cleaned)
    return {"title": re.sub(r"\s+", " ", parser.title).strip(),
            "text": "\n".join(lines),
            "links": parser.links[:50]}


def _reject_private_url(url: str) -> None:
    """SSRF guard: never fetch localhost / private-network addresses."""
    parsed = urllib.parse.urlparse(url or "")
    if parsed.scheme not in ("http", "https"):
        raise SearchUnavailableError(
            "Only http/https pages can be fetched.")
    host = (parsed.hostname or "").lower()
    if not host or host in ("localhost",) or host.endswith(".local"):
        raise SearchUnavailableError(
            "Refused: local-network addresses are never fetched.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return  # a hostname; DNS-rebinding defence is out of scope here
    if ip.is_private or ip.is_loopback or ip.is_link_local or \
            ip.is_reserved or ip.is_multicast:
        raise SearchUnavailableError(
            "Refused: private/loopback addresses are never fetched.")


def fetch_webpage(url: str, opener=None, timeout: float = 10.0,
                  max_bytes: int = 2_000_000) -> dict:
    """Fetch + extract one public page. Content stays untrusted data."""
    _reject_private_url(url)
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(
        url, headers={"User-Agent": _USER_AGENT})
    try:
        with opener(request, timeout=timeout) as response:
            content_type = ""
            headers = getattr(response, "headers", None)
            if headers is not None:
                content_type = headers.get("Content-Type", "") or ""
            raw = response.read(max_bytes)
    except SearchUnavailableError:
        raise
    except Exception as exc:
        raise SearchUnavailableError(
            f"Could not fetch the page ({exc}).") from exc
    if content_type and "html" not in content_type and \
            "text" not in content_type:
        raise SearchUnavailableError(
            f"Refused non-text content type: {content_type}")
    html = raw.decode("utf-8", errors="replace")
    extracted = extract_text_from_html(html)
    return {"url": url, "title": extracted["title"],
            "text": extracted["text"][:20000],
            "links": extracted["links"],
            "injection_findings": scan_untrusted_text(extracted["text"]),
            "trust": "untrusted_web_content"}
