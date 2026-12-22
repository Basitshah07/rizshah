"""Memory intelligence (Phase 7), pure stdlib.

TF-IDF + cosine retrieval over memories and conversation messages
(semantic-ish keyword relevance without any model download), an
offline extractive conversation summarizer, JSON export, and
approved-folder enforcement integrated with the PathGuard.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from ..core.path_guard import PathGuard, PathGuardError

_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "to", "of", "in",
    "on", "for", "and", "or", "my", "me", "i", "you", "it", "this",
    "that", "with", "at", "by", "from", "please",
    # Roman Urdu function words.
    "hai", "hain", "ka", "ki", "ke", "ko", "mein", "aur", "bhi",
    "karo", "kar", "mera", "meri", "mujhe", "ye", "yeh", "woh",
}


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", (text or "").lower())
            if w not in _STOPWORDS and len(w) > 1]


class TfidfIndex:
    """Small in-memory TF-IDF index with cosine ranking."""

    def __init__(self, documents: list[dict]):
        # documents: [{"id":..., "text":..., "source":...}]
        self.documents = documents
        self._tf = []
        df: Counter = Counter()
        for doc in documents:
            counts = Counter(tokenize(doc.get("text", "")))
            self._tf.append(counts)
            df.update(counts.keys())
        n = max(len(documents), 1)
        self._idf = {term: math.log((1 + n) / (1 + count)) + 1.0
                     for term, count in df.items()}
        self._vectors = [self._vectorize(counts) for counts in self._tf]

    def _vectorize(self, counts: Counter) -> dict:
        total = sum(counts.values()) or 1
        return {term: (count / total) * self._idf.get(term, 1.0)
                for term, count in counts.items()}

    @staticmethod
    def _cosine(a: dict, b: dict) -> float:
        if not a or not b:
            return 0.0
        dot = sum(value * b.get(term, 0.0) for term, value in a.items())
        norm_a = math.sqrt(sum(v * v for v in a.values()))
        norm_b = math.sqrt(sum(v * v for v in b.values()))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    def search(self, query: str, limit: int = 5) -> list[dict]:
        query_vector = self._vectorize(Counter(tokenize(query)))
        scored = []
        for doc, vector in zip(self.documents, self._vectors):
            score = self._cosine(query_vector, vector)
            if score > 0:
                scored.append({**doc, "score": round(score, 4)})
        scored.sort(key=lambda d: d["score"], reverse=True)
        return scored[:limit]


def summarize_text(text: str, max_sentences: int = 3) -> str:
    """Offline extractive summary: highest TF-IDF sentences, in
    original order. No model, no invented content."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+",
                                             text or "") if s.strip()]
    if len(sentences) <= max_sentences:
        return " ".join(sentences)
    index = TfidfIndex([{"id": i, "text": s}
                        for i, s in enumerate(sentences)])
    # Score each sentence against the whole text's vocabulary.
    whole = Counter(tokenize(text))
    ranked = []
    for i, vector in enumerate(index._vectors):
        score = sum(vector.get(term, 0.0) * count
                    for term, count in whole.items())
        ranked.append((score, i))
    chosen = sorted(i for _, i in
                    sorted(ranked, reverse=True)[:max_sentences])
    return " ".join(sentences[i] for i in chosen)


class MemoryIntelligence:
    """User-controlled memory layer over MemoryStore."""

    def __init__(self, store):
        self.store = store

    # -- retrieval ---------------------------------------------------------
    def _documents(self) -> list[dict]:
        docs = [{"id": m["id"], "source": "memory",
                 "category": m["category"], "text": m["content"]}
                for m in self.store.search_memories("")]
        docs += [{"id": m["id"], "source": "message",
                  "conversation_id": m["conversation_id"],
                  "role": m["role"], "text": m["content"]}
                 for m in self.store.all_messages()]
        docs += [{"id": p["id"], "source": "project",
                  "text": f"{p['name']} {p['stack']} {p['notes']} "
                          f"{p['path']}"}
                 for p in self.store.list_projects()]
        return docs

    def retrieve(self, query: str, limit: int = 5) -> list[dict]:
        if not self.store.memory_enabled():
            return []  # disabled memory retrieves nothing
        return TfidfIndex(self._documents()).search(query, limit=limit)

    # -- summarizer ----------------------------------------------------------
    def summarize_conversation(self, conversation_id: int,
                               max_sentences: int = 3) -> dict:
        messages = self.store.get_history(conversation_id, limit=200)
        text = "\n".join(
            f"{m['role']}: {m['content']}" for m in messages)
        return {"conversation_id": conversation_id,
                "message_count": len(messages),
                "summary": summarize_text(text, max_sentences)}

    # -- export / delete / disable ------------------------------------------
    def export_json(self, path=None) -> dict:
        data = self.store.export_memory()
        if path:
            Path(path).expanduser().write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8")
            return {"ok": True, "path": str(path),
                    "memories": len(data["memories"]),
                    "projects": len(data["projects"])}
        return data

    def delete_memory(self, memory_id: int) -> bool:
        return self.store.delete_memory(memory_id)

    def set_enabled(self, enabled: bool) -> dict:
        self.store.set_memory_enabled(enabled)
        return {"ok": True, "memory_enabled": self.store.memory_enabled()}

    # -- approved folders -----------------------------------------------------
    def approved_folder_guard(self) -> PathGuard | None:
        folders = self.store.approved_folders()
        return PathGuard(folders) if folders else None

    def is_path_approved(self, path) -> bool:
        guard = self.approved_folder_guard()
        if guard is None:
            return False  # no approved folders configured = none approved
        try:
            guard.resolve(path)
            return True
        except PathGuardError:
            return False

    def enforce_approved(self, path) -> Path:
        guard = self.approved_folder_guard()
        if guard is None:
            raise PathGuardError(
                "No approved folders are configured; file access is "
                "not approved anywhere yet.")
        return guard.resolve(path)
