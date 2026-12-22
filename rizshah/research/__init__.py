"""Research module (Phase 8): search, extraction, cited reports."""
from .guard import is_injection_attempt, scan_untrusted_text
from .report import build_research_report, classify_claims, run_research
from .web import (DuckDuckGoHtmlProvider, MockSearchProvider, SearchResult,
                  SearchUnavailableError, extract_text_from_html,
                  fetch_webpage, parse_duckduckgo_html)

__all__ = ["DuckDuckGoHtmlProvider", "MockSearchProvider", "SearchResult",
           "SearchUnavailableError", "build_research_report",
           "classify_claims", "extract_text_from_html", "fetch_webpage",
           "is_injection_attempt", "parse_duckduckgo_html", "run_research",
           "scan_untrusted_text"]
