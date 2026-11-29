"""Knowledge Base CRUD, document ingestion/chunking, and retrieval service."""

import hashlib
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.assets.knowledge.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from app.modules.assets.knowledge.rag import (
    EmbeddingProvider,
    LocalHashEmbeddingProvider,
    chunk_text,
    retrieve_hybrid,
)
from app.modules.assets.knowledge.schemas import (
    DocumentIngestRequest,
    KnowledgeBaseCreateRequest,
    RetrievedChunk,
)


async def create_kb(
    db: AsyncSession, tenant: TenantContext, payload: KnowledgeBaseCreateRequest
) -> KnowledgeBase:
    kb = KnowledgeBase(
        tenant_id=tenant.tenant_id,
        name=payload.name.strip(),
        description=payload.description,
        embedding_model=payload.embedding_model,
        chunk_size=payload.chunk_size,
        chunk_overlap=payload.chunk_overlap,
        retrieval_config=payload.retrieval_config,
    )
    db.add(kb)
    await db.commit()
    await db.refresh(kb)
    return kb


async def list_kbs(db: AsyncSession, tenant: TenantContext) -> list[KnowledgeBase]:
    result = await db.execute(
        select(KnowledgeBase)
        .where(KnowledgeBase.tenant_id == tenant.tenant_id)
        .order_by(KnowledgeBase.created_at.desc())
    )
    return list(result.scalars().all())


async def get_kb(db: AsyncSession, tenant: TenantContext, kb_id: UUID) -> KnowledgeBase:
    result = await db.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.id == kb_id, KnowledgeBase.tenant_id == tenant.tenant_id
        )
    )
    kb = result.scalar_one_or_none()
    if kb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found."
        )
    return kb


async def ingest_document(
    db: AsyncSession,
    tenant: TenantContext,
    kb_id: UUID,
    payload: DocumentIngestRequest,
    embedder: EmbeddingProvider | None = None,
) -> KnowledgeDocument:
    """Ingest, deduplicate, chunk, embed, and index a document into a Knowledge Base."""
    kb = await get_kb(db, tenant, kb_id)
    content_hash = hashlib.sha256(payload.content.encode("utf-8")).hexdigest()

    existing_res = await db.execute(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == tenant.tenant_id,
            KnowledgeDocument.kb_id == kb.id,
            KnowledgeDocument.content_hash == content_hash,
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing is not None:
        return existing

    chunks = chunk_text(payload.content, kb.chunk_size, kb.chunk_overlap)
    embedder = embedder or LocalHashEmbeddingProvider()
    embeddings = await embedder.embed_texts(chunks) if chunks else []

    doc = KnowledgeDocument(
        tenant_id=tenant.tenant_id,
        kb_id=kb.id,
        filename=payload.filename.strip(),
        content_hash=content_hash,
        status="ready",
        chunk_count=len(chunks),
        metadata_json=payload.metadata,
    )
    db.add(doc)
    await db.flush()

    for idx, (text, vec) in enumerate(zip(chunks, embeddings, strict=True)):
        db.add(
            KnowledgeChunk(
                tenant_id=tenant.tenant_id,
                kb_id=kb.id,
                document_id=doc.id,
                chunk_index=idx,
                content=text,
                embedding=vec,
                metadata_json={"filename": doc.filename, **payload.metadata},
            )
        )

    await db.commit()
    await db.refresh(doc)
    return doc


async def list_documents(
    db: AsyncSession, tenant: TenantContext, kb_id: UUID
) -> list[KnowledgeDocument]:
    await get_kb(db, tenant, kb_id)
    result = await db.execute(
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.tenant_id == tenant.tenant_id,
            KnowledgeDocument.kb_id == kb_id,
        )
        .order_by(KnowledgeDocument.created_at.desc())
    )
    return list(result.scalars().all())


async def retrieve_from_kb(
    db: AsyncSession,
    tenant: TenantContext,
    kb_id: UUID,
    query: str,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    await get_kb(db, tenant, kb_id)
    return await retrieve_hybrid(db, tenant, [kb_id], query=query, top_k=top_k)
