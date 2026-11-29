"""Text chunking, pluggable embeddings, and hybrid retrieval (Vector + Lexical + RRF)."""

import hashlib
import math
import re
from collections import Counter
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.assets.knowledge.models import KnowledgeChunk
from app.modules.assets.knowledge.schemas import RetrievedChunk

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    """Tokenize English words/numbers and individual CJK characters for hybrid matching."""
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def chunk_text(text: str, chunk_size: int = 512, chunk_overlap: int = 64) -> list[str]:
    """Split text into overlapping chunks respecting paragraph/newline boundaries when possible."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    step = max(1, chunk_size - min(chunk_overlap, chunk_size - 1))
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start += step
    return chunks


class EmbeddingProvider(Protocol):
    """Pluggable embedding provider interface (local hash fallback or OpenAI /embeddings)."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class LocalHashEmbeddingProvider:
    """Fast deterministic feature-hashing embedder (zero external dependency for dev/tests)."""

    def __init__(self, dims: int = 128) -> None:
        self.dims = dims

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dims
            tokens = tokenize(text)
            for tok in tokens:
                digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(digest[:4], "little") % self.dims
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _lexical_score(query_tokens: list[str], doc_text: str) -> float:
    if not query_tokens:
        return 0.0
    doc_counts = Counter(tokenize(doc_text))
    if not doc_counts:
        return 0.0
    score = 0.0
    for qt in set(query_tokens):
        tf = doc_counts.get(qt, 0)
        if tf > 0:
            score += 1.0 + math.log(1.0 + tf)
    return score / len(set(query_tokens))


async def retrieve_hybrid(
    db: AsyncSession,
    tenant: TenantContext,
    kb_ids: list[UUID],
    query: str,
    top_k: int = 5,
    embedder: EmbeddingProvider | None = None,
) -> list[RetrievedChunk]:
    """Perform tenant-isolated hybrid retrieval (Vector Cosine + Lexical + RRF)."""
    if not kb_ids:
        return []

    embedder = embedder or LocalHashEmbeddingProvider()
    query_vec = (await embedder.embed_texts([query]))[0]
    query_tokens = tokenize(query)

    result = await db.execute(
        select(KnowledgeChunk).where(
            KnowledgeChunk.tenant_id == tenant.tenant_id,
            KnowledgeChunk.kb_id.in_(kb_ids),
        )
    )
    chunks = list(result.scalars().all())
    if not chunks:
        return []

    vec_scored = [(chunk, _cosine_similarity(query_vec, chunk.embedding)) for chunk in chunks]
    lex_scored = [(chunk, _lexical_score(query_tokens, chunk.content)) for chunk in chunks]

    vec_ranked = sorted(vec_scored, key=lambda item: item[1], reverse=True)
    lex_ranked = sorted(lex_scored, key=lambda item: item[1], reverse=True)

    rrf_k = 60.0
    rrf_scores: dict[UUID, float] = {}
    chunk_map: dict[UUID, KnowledgeChunk] = {}

    for rank, (chunk, score) in enumerate(vec_ranked, start=1):
        chunk_map[chunk.id] = chunk
        if score > 0:
            rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (rrf_k + rank)

    for rank, (chunk, score) in enumerate(lex_ranked, start=1):
        chunk_map[chunk.id] = chunk
        if score > 0:
            rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (rrf_k + rank)

    if not rrf_scores:
        # Fall back to top vector candidates if no positive lexical/vector match
        for rank, (chunk, _) in enumerate(vec_ranked[:top_k], start=1):
            rrf_scores[chunk.id] = 1.0 / (rrf_k + rank)

    top_ids = sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    return [
        RetrievedChunk(
            chunk_id=cid,
            document_id=chunk_map[cid].document_id,
            kb_id=chunk_map[cid].kb_id,
            chunk_index=chunk_map[cid].chunk_index,
            content=chunk_map[cid].content,
            score=round(score, 6),
            metadata=chunk_map[cid].metadata_json,
        )
        for cid, score in top_ids
    ]
