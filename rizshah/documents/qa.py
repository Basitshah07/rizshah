"""Offline extractive document summary + Q&A (no model, no invention).

Answers are sentences copied from the document itself, ranked by TF-IDF
overlap with the question. If nothing matches, RIZSHAH says so instead
of making an answer up.
"""
from __future__ import annotations

import re

from ..memory.intelligence import TfidfIndex, summarize_text, tokenize


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "")
            if len(s.strip()) >= 15]


def summarize_document_text(text: str, max_sentences: int = 5,
                            language: str = "english") -> dict:
    summary = summarize_text(text, max_sentences=max_sentences)
    roman = language in ("roman_urdu", "urdu_script")
    note = ("Ye khulasa document ki apni lines se banaya gaya hai "
            "(offline extractive), kuch invent nahi kiya."
            if roman else
            "This summary is built from the document's own sentences "
            "(offline extractive); nothing was invented.")
    return {"summary": summary, "note": note,
            "sentence_count": len(split_sentences(text))}


def answer_question(text: str, question: str, max_sentences: int = 3,
                    language: str = "english") -> dict:
    roman = language in ("roman_urdu", "urdu_script")
    sentences = split_sentences(text)
    if not sentences or not tokenize(question):
        return {"answer": "", "found": False, "evidence": [],
                "message": ("Document mein is sawal ka jawab nahi mila."
                            if roman else
                            "No answer to that question was found in "
                            "the document.")}
    index = TfidfIndex([{"id": i, "text": s}
                        for i, s in enumerate(sentences)])
    hits = index.search(question, limit=max_sentences)
    if not hits:
        return {"answer": "", "found": False, "evidence": [],
                "message": ("Document mein is sawal ka jawab nahi mila, "
                            "aur main jawab invent nahi karunga."
                            if roman else
                            "No answer found in the document, and I "
                            "will not invent one.")}
    evidence = [{"sentence": sentences[h["id"]], "score": h["score"]}
                for h in hits]
    return {"answer": " ".join(e["sentence"] for e in evidence),
            "found": True, "evidence": evidence,
            "message": ("Jawab document ki in lines se liya gaya hai."
                        if roman else
                        "Answer taken from these lines of the document.")}
