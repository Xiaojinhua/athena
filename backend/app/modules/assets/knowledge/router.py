"""HTTP routes for Knowledge Base management, document ingestion, and retrieval debug."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.assets.knowledge import service
from app.modules.assets.knowledge.schemas import (
    DocumentIngestRequest,
    DocumentResponse,
    KnowledgeBaseCreateRequest,
    KnowledgeBaseResponse,
    RetrieveRequest,
    RetrieveResponse,
)
from app.modules.auth.deps import get_current_tenant

router = APIRouter(prefix="/knowledge-bases", tags=["assets:knowledge"])


@router.get("/ping")
async def knowledge_ping() -> dict[str, str]:
    """Health ping confirming knowledge router is mounted."""
    return {"module": "assets.knowledge", "status": "ready"}


@router.post("", response_model=KnowledgeBaseResponse, status_code=status.HTTP_201_CREATED)
async def create_kb(
    payload: KnowledgeBaseCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> KnowledgeBaseResponse:
    kb = await service.create_kb(db, tenant, payload)
    return KnowledgeBaseResponse.model_validate(kb)


@router.get("", response_model=list[KnowledgeBaseResponse])
async def list_kbs(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[KnowledgeBaseResponse]:
    kbs = await service.list_kbs(db, tenant)
    return [KnowledgeBaseResponse.model_validate(k) for k in kbs]


@router.post(
    "/{kb_id}/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED
)
async def ingest_document(
    kb_id: UUID,
    payload: DocumentIngestRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    doc = await service.ingest_document(db, tenant, kb_id, payload)
    return DocumentResponse.model_validate(doc)


@router.get("/{kb_id}/documents", response_model=list[DocumentResponse])
async def list_documents(
    kb_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[DocumentResponse]:
    docs = await service.list_documents(db, tenant, kb_id)
    return [DocumentResponse.model_validate(d) for d in docs]


@router.post("/{kb_id}/retrieve", response_model=RetrieveResponse)
async def retrieve_debug(
    kb_id: UUID,
    payload: RetrieveRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> RetrieveResponse:
    results = await service.retrieve_from_kb(db, tenant, kb_id, payload.query, payload.top_k)
    return RetrieveResponse(query=payload.query, results=results)
