"""Local knowledge base retrieval for the knowledge/general-question flow.

This is deliberately deterministic for the first RAG slice: no network, no
embedding service, and stable retrieval traces for unit tests. The public
interface is small enough that an embeddings/reranker backend can replace the
lexical scorer later without changing the agent/eval contracts.
"""

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache

import yaml

from . import config

_TOKEN_RE = re.compile(r"[a-z0-9]+")
MIN_SEARCH_SCORE = 4
_STOPWORDS = {
    "a",
    "about",
    "am",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "i",
    "if",
    "in",
    "is",
    "it",
    "me",
    "meridian",
    "my",
    "of",
    "on",
    "or",
    "policies",
    "policy",
    "the",
    "there",
    "to",
    "what",
    "when",
    "why",
    "with",
    "you",
}


@dataclass(frozen=True)
class KnowledgeChunk:
    id: str
    topic: str
    audience: str
    visibility: str
    effective_date: str
    title: str
    public_title: str
    summary: str
    text: str
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class KnowledgeBase:
    version: str
    content_hash: str
    chunks: tuple[KnowledgeChunk, ...]

    def by_id(self) -> dict[str, KnowledgeChunk]:
        return {chunk.id: chunk for chunk in self.chunks}


def _tokens(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS}


def _chunk_match(query_tokens: set[str], chunk: KnowledgeChunk) -> tuple[int, set[str]]:
    title_tokens = _tokens(chunk.title)
    summary_tokens = _tokens(chunk.summary)
    body_tokens = _tokens(chunk.text)
    tag_tokens = set(chunk.tags) | _tokens(chunk.topic)
    matched_tokens = query_tokens & (title_tokens | summary_tokens | body_tokens | tag_tokens)
    score = (
        5 * len(query_tokens & title_tokens)
        + 3 * len(query_tokens & tag_tokens)
        + 2 * len(query_tokens & summary_tokens)
        + len(query_tokens & body_tokens)
    )
    return score, matched_tokens


@lru_cache(maxsize=1)
def load_knowledge_base() -> KnowledgeBase:
    raw = config.KNOWLEDGE_BASE_PATH.read_bytes()
    content_hash = hashlib.sha256(raw).hexdigest()[:16]
    data = yaml.safe_load(raw) or {}
    chunks = []
    seen = set()
    for item in data.get("chunks", []):
        chunk_id = item["id"]
        if chunk_id in seen:
            raise ValueError(f"duplicate knowledge chunk id: {chunk_id}")
        seen.add(chunk_id)
        chunks.append(
            KnowledgeChunk(
                id=chunk_id,
                topic=item["topic"],
                audience=item["audience"],
                visibility=item["visibility"],
                effective_date=str(item["effective_date"]),
                title=item["title"],
                public_title=item.get("public_title", item["title"]),
                summary=item["summary"],
                text=item["text"],
                tags=tuple(item.get("tags", [])),
            )
        )
    return KnowledgeBase(version=data["version"], content_hash=content_hash, chunks=tuple(chunks))


def search(query: str, top_k: int = 3) -> list[dict]:
    kb = load_knowledge_base()
    query_tokens = _tokens(query)
    if not query_tokens:
        return []

    scored = []
    for chunk in kb.chunks:
        score, matched_tokens = _chunk_match(query_tokens, chunk)
        if score >= MIN_SEARCH_SCORE and matched_tokens:
            scored.append((score, chunk))
    scored.sort(key=lambda pair: (-pair[0], pair[1].id))

    return [
        {
            "id": chunk.id,
            "title": chunk.title,
            "public_title": chunk.public_title,
            "summary": chunk.summary,
            "topic": chunk.topic,
            "score": score,
        }
        for score, chunk in scored[:top_k]
    ]


def retrieve(source_ids: list[str]) -> list[dict]:
    kb = load_knowledge_base()
    by_id = kb.by_id()
    chunks = []
    for source_id in source_ids:
        chunk = by_id.get(source_id)
        if not chunk:
            continue
        chunks.append(
            {
                "id": chunk.id,
                "topic": chunk.topic,
                "audience": chunk.audience,
                "visibility": chunk.visibility,
                "effective_date": chunk.effective_date,
                "title": chunk.title,
                "public_title": chunk.public_title,
                "summary": chunk.summary,
                "answer_guidance": chunk.summary,
                "text": chunk.text,
            }
        )
    return chunks


def all_source_ids() -> set[str]:
    return set(load_knowledge_base().by_id())


def all_chunk_texts() -> dict[str, str]:
    return {chunk.id: chunk.text for chunk in load_knowledge_base().chunks}
