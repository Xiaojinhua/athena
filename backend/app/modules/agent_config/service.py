"""Services for Model Providers, Agent drafts, Prompt versions, and immutable Releases."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_secret, mask_secret
from app.core.tenant import TenantContext
from app.modules.agent_config.models import (
    Agent,
    AgentPromptVersion,
    AgentRelease,
    ModelProvider,
)
from app.modules.agent_config.schemas import (
    AgentCreateRequest,
    AgentUpdateRequest,
    ModelProviderCreateRequest,
    ModelProviderUpdateRequest,
    PromptVersionCreateRequest,
    ReleaseCreateRequest,
)


async def create_model_provider(
    db: AsyncSession,
    tenant: TenantContext,
    payload: ModelProviderCreateRequest,
) -> ModelProvider:
    provider = ModelProvider(
        tenant_id=tenant.tenant_id,
        name=payload.name.strip(),
        provider_type=payload.provider_type,
        base_url=payload.base_url.rstrip("/"),
        encrypted_api_key=encrypt_secret(payload.api_key),
        masked_api_key=mask_secret(payload.api_key),
        default_models=payload.default_models,
        rate_limit_rpm=payload.rate_limit_rpm,
        rate_limit_tpm=payload.rate_limit_tpm,
    )
    db.add(provider)
    await db.commit()
    await db.refresh(provider)
    return provider


async def list_model_providers(db: AsyncSession, tenant: TenantContext) -> list[ModelProvider]:
    result = await db.execute(
        select(ModelProvider)
        .where(ModelProvider.tenant_id == tenant.tenant_id, ModelProvider.is_active.is_(True))
        .order_by(ModelProvider.created_at.desc())
    )
    return list(result.scalars().all())


async def get_model_provider(
    db: AsyncSession, tenant: TenantContext, provider_id: UUID
) -> ModelProvider:
    result = await db.execute(
        select(ModelProvider).where(
            ModelProvider.id == provider_id,
            ModelProvider.tenant_id == tenant.tenant_id,
            ModelProvider.is_active.is_(True),
        )
    )
    provider = result.scalar_one_or_none()
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Model provider not found."
        )
    return provider


async def update_model_provider(
    db: AsyncSession,
    tenant: TenantContext,
    provider_id: UUID,
    payload: ModelProviderUpdateRequest,
) -> ModelProvider:
    provider = await get_model_provider(db, tenant, provider_id)
    if payload.name is not None:
        provider.name = payload.name.strip()
    if payload.provider_type is not None:
        provider.provider_type = payload.provider_type
    if payload.base_url is not None:
        provider.base_url = payload.base_url.rstrip("/")
    if payload.api_key is not None and payload.api_key.strip():
        clean_key = payload.api_key.strip()
        provider.encrypted_api_key = encrypt_secret(clean_key)
        provider.masked_api_key = mask_secret(clean_key)
    if payload.default_models is not None:
        provider.default_models = payload.default_models
    if payload.rate_limit_rpm is not None:
        provider.rate_limit_rpm = payload.rate_limit_rpm
    if payload.rate_limit_tpm is not None:
        provider.rate_limit_tpm = payload.rate_limit_tpm
    await db.commit()
    await db.refresh(provider)
    return provider


async def delete_model_provider(
    db: AsyncSession, tenant: TenantContext, provider_id: UUID
) -> None:
    provider = await get_model_provider(db, tenant, provider_id)
    provider.is_active = False
    await db.commit()


async def create_agent(
    db: AsyncSession,
    tenant: TenantContext,
    payload: AgentCreateRequest,
) -> Agent:
    draft = payload.draft_config.model_dump(mode="json")
    agent = Agent(
        tenant_id=tenant.tenant_id,
        name=payload.name.strip(),
        description=payload.description,
        draft_config=draft,
    )
    db.add(agent)
    await db.flush()

    initial_prompt = AgentPromptVersion(
        tenant_id=tenant.tenant_id,
        agent_id=agent.id,
        version_num=1,
        system_prompt=payload.draft_config.system_prompt,
        commit_message="Initial prompt version",
        created_by=tenant.user_id,
    )
    db.add(initial_prompt)
    await db.commit()
    await db.refresh(agent)
    return agent


async def list_agents(db: AsyncSession, tenant: TenantContext) -> list[Agent]:
    result = await db.execute(
        select(Agent)
        .where(Agent.tenant_id == tenant.tenant_id, Agent.status != "deleted")
        .order_by(Agent.created_at.desc())
    )
    return list(result.scalars().all())


async def get_agent(db: AsyncSession, tenant: TenantContext, agent_id: UUID) -> Agent:
    result = await db.execute(
        select(Agent).where(
            Agent.id == agent_id,
            Agent.tenant_id == tenant.tenant_id,
            Agent.status != "deleted",
        )
    )
    agent = result.scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    return agent


async def update_agent(
    db: AsyncSession,
    tenant: TenantContext,
    agent_id: UUID,
    payload: AgentUpdateRequest,
) -> Agent:
    agent = await get_agent(db, tenant, agent_id)
    if payload.name is not None:
        agent.name = payload.name.strip()
    if payload.description is not None:
        agent.description = payload.description
    if payload.draft_config is not None:
        agent.draft_config = payload.draft_config.model_dump(mode="json")
    await db.commit()
    await db.refresh(agent)
    return agent


async def delete_agent(db: AsyncSession, tenant: TenantContext, agent_id: UUID) -> None:
    agent = await get_agent(db, tenant, agent_id)
    agent.status = "deleted"
    await db.commit()


async def create_prompt_version(
    db: AsyncSession,
    tenant: TenantContext,
    agent_id: UUID,
    payload: PromptVersionCreateRequest,
) -> AgentPromptVersion:
    agent = await get_agent(db, tenant, agent_id)
    max_ver_result = await db.execute(
        select(func.coalesce(func.max(AgentPromptVersion.version_num), 0)).where(
            AgentPromptVersion.tenant_id == tenant.tenant_id,
            AgentPromptVersion.agent_id == agent.id,
        )
    )
    next_version = int(max_ver_result.scalar_one()) + 1

    prompt_ver = AgentPromptVersion(
        tenant_id=tenant.tenant_id,
        agent_id=agent.id,
        version_num=next_version,
        system_prompt=payload.system_prompt,
        variables_schema=payload.variables_schema,
        commit_message=payload.commit_message,
        created_by=tenant.user_id,
    )
    db.add(prompt_ver)

    updated_draft = dict(agent.draft_config)
    updated_draft["system_prompt"] = payload.system_prompt
    agent.draft_config = updated_draft

    await db.commit()
    await db.refresh(prompt_ver)
    return prompt_ver


async def list_prompt_versions(
    db: AsyncSession, tenant: TenantContext, agent_id: UUID
) -> list[AgentPromptVersion]:
    await get_agent(db, tenant, agent_id)
    result = await db.execute(
        select(AgentPromptVersion)
        .where(
            AgentPromptVersion.tenant_id == tenant.tenant_id,
            AgentPromptVersion.agent_id == agent_id,
        )
        .order_by(AgentPromptVersion.version_num.desc())
    )
    return list(result.scalars().all())


async def publish_release(
    db: AsyncSession,
    tenant: TenantContext,
    agent_id: UUID,
    payload: ReleaseCreateRequest,
) -> AgentRelease:
    """Freeze draft config + selected/latest prompt into an immutable AgentRelease."""
    agent = await get_agent(db, tenant, agent_id)

    prompt_text = agent.draft_config.get("system_prompt", "You are a helpful AI assistant.")
    prompt_version_num: int | None = None

    if payload.prompt_version_id is not None:
        pv_res = await db.execute(
            select(AgentPromptVersion).where(
                AgentPromptVersion.id == payload.prompt_version_id,
                AgentPromptVersion.tenant_id == tenant.tenant_id,
                AgentPromptVersion.agent_id == agent.id,
            )
        )
        pv = pv_res.scalar_one_or_none()
        if pv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Prompt version not found."
            )
        prompt_text = pv.system_prompt
        prompt_version_num = pv.version_num

    snapshot = {
        **agent.draft_config,
        "system_prompt": prompt_text,
        "prompt_version_num": prompt_version_num,
        "release_version": payload.release_version,
    }

    await db.execute(
        update(AgentRelease)
        .where(
            AgentRelease.tenant_id == tenant.tenant_id,
            AgentRelease.agent_id == agent.id,
            AgentRelease.is_active.is_(True),
        )
        .values(is_active=False)
    )

    release = AgentRelease(
        tenant_id=tenant.tenant_id,
        agent_id=agent.id,
        release_version=payload.release_version,
        snapshot=snapshot,
        is_active=True,
        published_by=tenant.user_id,
    )
    db.add(release)
    await db.flush()

    agent.active_release_id = release.id
    await db.commit()
    await db.refresh(release)
    return release


async def list_releases(
    db: AsyncSession, tenant: TenantContext, agent_id: UUID
) -> list[AgentRelease]:
    await get_agent(db, tenant, agent_id)
    result = await db.execute(
        select(AgentRelease)
        .where(
            AgentRelease.tenant_id == tenant.tenant_id,
            AgentRelease.agent_id == agent_id,
        )
        .order_by(AgentRelease.published_at.desc())
    )
    return list(result.scalars().all())


async def get_active_release(
    db: AsyncSession, tenant: TenantContext, agent_id: UUID, release_id: UUID | None = None
) -> AgentRelease:
    agent = await get_agent(db, tenant, agent_id)
    target_id = release_id or agent.active_release_id
    if target_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Agent has no active release. Publish a release first or use playground.",
        )
    result = await db.execute(
        select(AgentRelease).where(
            AgentRelease.id == target_id,
            AgentRelease.tenant_id == tenant.tenant_id,
            AgentRelease.agent_id == agent.id,
        )
    )
    release = result.scalar_one_or_none()
    if release is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Release not found.")
    return release
