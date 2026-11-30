"""HTTP routes for Model Providers, Agents, Prompt Versions, and Releases."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.agent_config import service
from app.modules.agent_config.schemas import (
    AgentCreateRequest,
    AgentResponse,
    AgentUpdateRequest,
    ModelProviderCreateRequest,
    ModelProviderResponse,
    ModelProviderUpdateRequest,
    PromptVersionCreateRequest,
    PromptVersionResponse,
    ReleaseCreateRequest,
    ReleaseResponse,
)
from app.modules.auth.deps import get_current_tenant

router = APIRouter(tags=["agent_config"])


@router.get("/agents/ping")
async def agent_config_ping() -> dict[str, str]:
    """Health ping confirming agent_config router is mounted."""
    return {"module": "agent_config", "status": "ready"}


# --- Model Providers ---


@router.post(
    "/model-providers",
    response_model=ModelProviderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_provider(
    payload: ModelProviderCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> ModelProviderResponse:
    provider = await service.create_model_provider(db, tenant, payload)
    return ModelProviderResponse.model_validate(provider)


@router.get("/model-providers", response_model=list[ModelProviderResponse])
async def list_providers(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[ModelProviderResponse]:
    providers = await service.list_model_providers(db, tenant)
    return [ModelProviderResponse.model_validate(p) for p in providers]


@router.patch("/model-providers/{provider_id}", response_model=ModelProviderResponse)
async def update_provider(
    provider_id: UUID,
    payload: ModelProviderUpdateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> ModelProviderResponse:
    provider = await service.update_model_provider(db, tenant, provider_id, payload)
    return ModelProviderResponse.model_validate(provider)


@router.delete("/model-providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(
    provider_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    await service.delete_model_provider(db, tenant, provider_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Agents ---


@router.post("/agents", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    payload: AgentCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> AgentResponse:
    agent = await service.create_agent(db, tenant, payload)
    return AgentResponse.model_validate(agent)


@router.get("/agents", response_model=list[AgentResponse])
async def list_agents(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[AgentResponse]:
    agents = await service.list_agents(db, tenant)
    return [AgentResponse.model_validate(a) for a in agents]


@router.get("/agents/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> AgentResponse:
    agent = await service.get_agent(db, tenant, agent_id)
    return AgentResponse.model_validate(agent)


@router.patch("/agents/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: UUID,
    payload: AgentUpdateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> AgentResponse:
    agent = await service.update_agent(db, tenant, agent_id, payload)
    return AgentResponse.model_validate(agent)


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    agent_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    await service.delete_agent(db, tenant, agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Prompt Versions ---


@router.post(
    "/agents/{agent_id}/prompts",
    response_model=PromptVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_prompt_version(
    agent_id: UUID,
    payload: PromptVersionCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> PromptVersionResponse:
    pv = await service.create_prompt_version(db, tenant, agent_id, payload)
    return PromptVersionResponse.model_validate(pv)


@router.get("/agents/{agent_id}/prompts", response_model=list[PromptVersionResponse])
async def list_prompt_versions(
    agent_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[PromptVersionResponse]:
    versions = await service.list_prompt_versions(db, tenant, agent_id)
    return [PromptVersionResponse.model_validate(v) for v in versions]


# --- Releases ---


@router.post(
    "/agents/{agent_id}/releases",
    response_model=ReleaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def publish_release(
    agent_id: UUID,
    payload: ReleaseCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> ReleaseResponse:
    release = await service.publish_release(db, tenant, agent_id, payload)
    return ReleaseResponse.model_validate(release)


@router.get("/agents/{agent_id}/releases", response_model=list[ReleaseResponse])
async def list_releases(
    agent_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[ReleaseResponse]:
    releases = await service.list_releases(db, tenant, agent_id)
    return [ReleaseResponse.model_validate(r) for r in releases]
