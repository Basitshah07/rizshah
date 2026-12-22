"""Research report builder with citations + verified/uncertain labelling.

Honesty rule: a claim is only labelled "corroborated" when a very similar
sentence appears in sources from at least two different domains. Everything
else is labelled single-source / uncertain. Web text is quoted as data;
instruction-like content is flagged, never followed.
"""
from __future__ import annotations

import re
import urllib.parse
from collections import Counter

from ..memory.intelligence import tokenize
from .guard import scan_untrusted_text
from .web import SearchResult


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text or "")
    return [p.strip() for p in parts if len(p.strip()) >= 40]


def _similarity(a: str, b: str) -> float:
    ta, tb = set(tokenize(a)), set(tokenize(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def classify_claims(results: list[SearchResult]) -> dict:
    """Split snippet sentences into corroborated vs single-source."""
    per_source = []
    for idx, result in enumerate(results):
        domain = urllib.parse.urlparse(result.url).netloc
        for sentence in _sentences(result.snippet):
            per_source.append((idx, domain, sentence))
    corroborated, uncertain, used = [], [], set()
    for i, (idx, domain, sentence) in enumerate(per_source):
        if i in used:
            continue
        partners = [j for j, (jdx, jdom, jsent) in enumerate(per_source)
                    if j != i and jdom != domain
                    and _similarity(sentence, jsent) >= 0.6]
        if partners:
            corroborated.append({
                "claim": sentence,
                "sources": sorted({idx} | {per_source[j][0]
                                            for j in partners})})
            used.add(i)
            used.update(partners)
        else:
            uncertain.append({"claim": sentence, "sources": [idx]})
            used.add(i)
    return {"corroborated": corroborated, "uncertain": uncertain}


def build_research_report(query: str, results: list[SearchResult],
                          language: str = "english") -> dict:
    roman = language in ("roman_urdu", "urdu_script")
    claims = classify_claims(results)
    findings = []
    for result in results:
        findings.extend(scan_untrusted_text(
            f"{result.title} {result.snippet}"))

    lines = [f"# Research: {query}", ""]
    if roman:
        lines.append("Ye report web sources par mabni hai. Jo baat do ya "
                     "zyada alag sources se confirm hui woh alag likhi "
                     "hai; baqi single-source hai, usay pakka sach na "
                     "samjho.")
    else:
        lines.append("This report is built from web sources. Claims "
                     "confirmed by two or more independent sources are "
                     "listed separately; the rest is single-source and "
                     "should not be treated as certain.")
    lines.append("")
    lines.append("## " + ("Confirm shuda baatein (2+ sources)"
                          if roman else "Corroborated (2+ sources)"))
    if claims["corroborated"]:
        for item in claims["corroborated"]:
            refs = ", ".join(f"[{i + 1}]" for i in item["sources"])
            lines.append(f"- {item['claim']} {refs}")
    else:
        lines.append("- " + ("Koi baat do sources se confirm nahi hui."
                             if roman else
                             "No claim was corroborated by 2+ sources."))
    lines.append("")
    lines.append("## " + ("Single-source (ghair-yaqeeni)"
                          if roman else "Single-source (uncertain)"))
    if claims["uncertain"]:
        for item in claims["uncertain"]:
            refs = ", ".join(f"[{i + 1}]" for i in item["sources"])
            lines.append(f"- {item['claim']} {refs}")
    else:
        lines.append("- " + ("Kuch nahi." if roman else "None."))
    if findings:
        lines.append("")
        lines.append("## " + ("Security warning" if not roman
                              else "Security warning"))
        lines.append(
            "Kuch source text mein instruction jaisi baatein mili hain. "
            "RIZSHAH ne un par amal nahi kiya; web content sirf data hai."
            if roman else
            "Some source text contained instruction-like content. "
            "RIZSHAH did not act on it; web content is data only.")
        for finding in findings:
            lines.append(f"- Flagged: {finding['type']}")
    lines.append("")
    lines.append("## Sources")
    for i, result in enumerate(results, 1):
        lines.append(f"{i}. [{result.title}]({result.url})"
                     + (f" — {result.snippet}" if result.snippet else ""))
    if not results:
        lines.append("- " + ("Koi source nahi mila." if roman
                             else "No sources found."))
    return {"query": query, "report_markdown": "\n".join(lines),
            "sources": [r.to_dict() for r in results],
            "corroborated_count": len(claims["corroborated"]),
            "uncertain_count": len(claims["uncertain"]),
            "injection_findings": findings,
            "trust": "untrusted_web_content"}


def run_research(query: str, provider, max_results: int = 5,
                 language: str = "english") -> dict:
    results = provider.search(query, max_results=max_results)
    report = build_research_report(query, results, language=language)
    report["provider"] = getattr(provider, "name", "unknown")
    return report
