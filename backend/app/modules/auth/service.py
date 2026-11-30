"""Business logic for user registration, login, and API key management."""

import re
import secrets
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    generate_api_key,
    hash_password,
    verify_password,
)
from app.core.tenant import TenantContext
from app.modules.agent_config import service as agent_service
from app.modules.agent_config.schemas import (
    AgentCreateRequest,
    AgentDraftConfig,
    ModelProviderCreateRequest,
)
from app.modules.assets.knowledge import service as knowledge_service
from app.modules.assets.knowledge.schemas import DocumentIngestRequest, KnowledgeBaseCreateRequest
from app.modules.assets.skills import service as skill_service
from app.modules.assets.skills.schemas import SkillCreateRequest
from app.modules.auth.models import ApiKey, Tenant, User
from app.modules.auth.schemas import (
    ApiKeyCreateRequest,
    ApiKeyCreateResponse,
    AuthTokenResponse,
    DemoSessionRequest,
    LoginRequest,
    RegisterRequest,
    UserProfile,
)


async def register_user(db: AsyncSession, payload: RegisterRequest) -> AuthTokenResponse:
    """Register a user and provision a 1:1 personal tenant workspace."""
    email = payload.email.strip().lower()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        )

    tenant = Tenant(name=f"{payload.display_name}'s Workspace")
    db.add(tenant)
    await db.flush()

    user = User(
        tenant_id=tenant.id,
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id)
    return AuthTokenResponse(access_token=token, user=UserProfile.model_validate(user))


async def login_user(db: AsyncSession, payload: LoginRequest) -> AuthTokenResponse:
    """Authenticate an existing user and return a signed JWT."""
    email = payload.email.strip().lower()
    result = await db.execute(select(User).where(User.email == email, User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id)
    return AuthTokenResponse(access_token=token, user=UserProfile.model_validate(user))


async def provision_demo_session(
    db: AsyncSession, payload: DemoSessionRequest
) -> AuthTokenResponse:
    """Provision or resume an isolated guest demo workspace with sample assets."""
    raw_id = re.sub(r"[^a-zA-Z0-9_-]", "", (payload.client_id or "").strip())
    if len(raw_id) < 4:
        raw_id = secrets.token_hex(6)
    clean_id = raw_id[:40].lower()
    demo_email = f"demo-{clean_id}@demo.athena.local"

    existing_res = await db.execute(
        select(User).where(User.email == demo_email, User.is_active.is_(True))
    )
    existing_user = existing_res.scalar_one_or_none()
    if existing_user is not None:
        token = create_access_token(
            user_id=existing_user.id, tenant_id=existing_user.tenant_id
        )
        return AuthTokenResponse(
            access_token=token, user=UserProfile.model_validate(existing_user)
        )

    tenant = Tenant(name=f"Demo Workspace ({clean_id[:8]})")
    db.add(tenant)
    await db.flush()

    user = User(
        tenant_id=tenant.id,
        email=demo_email,
        password_hash=hash_password(secrets.token_urlsafe(24)),
        display_name=f"体验访客 ({clean_id[:6]})",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    demo_ctx = TenantContext(tenant_id=user.tenant_id, user_id=user.id, auth_type="jwt")

    provider = await agent_service.create_model_provider(
        db,
        demo_ctx,
        ModelProviderCreateRequest(
            name="Athena 内置体验网关 (Mock)",
            provider_type="demo_mock",
            base_url="https://demo.athena.local/v1",
            api_key="sk-athena-demo-built-in",
            default_models=["athena-demo-react-v1", "athena-demo-fast"],
        ),
    )

    skill = await skill_service.create_skill(
        db,
        demo_ctx,
        SkillCreateRequest(
            name="故障排查标准作业程序",
            slug="incident-triage",
            description="当需要定位线上接口延迟、5xx 错误或配置异常时加载此排障手册。",
            instructions_md=(
                "# 故障排查标准流程\n"
                "1. 检查目标环境与 Trace 延迟分布（TTFT / P95）。\n"
                "2. 核对模型供应商配置及容灾回退链是否生效。\n"
                "3. 结合知识库文档给出根因分析与恢复建议。"
            ),
        ),
    )

    kb = await knowledge_service.create_kb(
        db,
        demo_ctx,
        KnowledgeBaseCreateRequest(
            name="Athena 平台架构手册",
            description="内置体验知识库：包含多租户隔离、ReAct 引擎与 OpenAI 兼容协议说明。",
            chunk_size=512,
            chunk_overlap=64,
        ),
    )
    await knowledge_service.ingest_document(
        db,
        demo_ctx,
        kb.id,
        DocumentIngestRequest(
            filename="athena-architecture-faq.md",
            content=(
                "# Athena Agent Platform 架构 FAQ\n\n"
                "Athena 采用多租户强隔离设计，每个请求通过 JWT 或 ath_ 前缀 Key "
                "解析 TenantContext。\n"
                "运行时由 NativeReActEngine 驱动，支持模型容灾回退链（fallback_models）、"
                "Skills 渐进式披露（load_skill）、混合 RAG 检索（search_knowledge）"
                "以及 Remote MCP 熔断保护。\n"
                "生产环境调用可通过 /api/v1/runtime/openai 接入任意 OpenAI SDK。"
            ),
        ),
    )

    await agent_service.create_agent(
        db,
        demo_ctx,
        AgentCreateRequest(
            name="Athena 架构与排障专家 (体验示例)",
            description="预置知识库检索与 Skill 的体验版 ReAct Agent，可免密直接对话测试。",
            draft_config=AgentDraftConfig(
                model_provider_id=provider.id,
                model_name="athena-demo-react-v1",
                temperature=0.4,
                top_p=0.95,
                max_tokens=2048,
                max_steps=10,
                system_prompt=(
                    "# Role\n"
                    "你是运行在 {{env_name}} 环境的 Athena 架构与排障专家。\n\n"
                    "# Workflow\n"
                    "1. 遇到平台架构或故障排查问题时，优先调用 `search_knowledge` 检索文档，"
                    "必要时加载 `incident-triage` 技能。\n"
                    "2. 结合检索结果给出结构化、可落地的建议。"
                ),
                opening_message=(
                    "欢迎进入 Athena 免登录体验版！我已预挂载「Athena 平台架构手册」"
                    "与排障 Skill，可直接点击下方问题或自由提问。"
                ),
                suggested_questions=[
                    "Athena 的多租户隔离和 ReAct 工具调用是如何设计的？",
                    "如何接入自己的 OpenAI / DeepSeek 模型供应商？",
                ],
                variables_schema={
                    "env_name": {
                        "description": "当前演示环境标识",
                        "default_value": "production",
                        "required": False,
                    }
                },
                skill_ids=[skill.id],
                knowledge_base_ids=[kb.id],
            ),
        ),
    )

    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id)
    return AuthTokenResponse(access_token=token, user=UserProfile.model_validate(user))


async def get_user_profile(db: AsyncSession, tenant: TenantContext) -> UserProfile:
    """Fetch the authenticated user's profile strictly within their tenant."""
    result = await db.execute(
        select(User).where(User.id == tenant.user_id, User.tenant_id == tenant.tenant_id)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return UserProfile.model_validate(user)


async def list_api_keys(db: AsyncSession, tenant: TenantContext) -> list[ApiKey]:
    """List all active API keys belonging to the current tenant."""
    result = await db.execute(
        select(ApiKey)
        .where(ApiKey.tenant_id == tenant.tenant_id, ApiKey.is_active.is_(True))
        .order_by(ApiKey.created_at.desc())
    )
    return list(result.scalars().all())


async def create_api_key(
    db: AsyncSession,
    tenant: TenantContext,
    payload: ApiKeyCreateRequest,
) -> ApiKeyCreateResponse:
    """Create a new tenant-scoped API key and return its plaintext value once."""
    plaintext, prefix, key_hash = generate_api_key()
    api_key = ApiKey(
        tenant_id=tenant.tenant_id,
        user_id=tenant.user_id,
        name=payload.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        scopes=payload.scopes,
    )
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)
    return ApiKeyCreateResponse(
        id=api_key.id,
        name=api_key.name,
        key_prefix=api_key.key_prefix,
        scopes=api_key.scopes,
        is_active=api_key.is_active,
        last_used_at=api_key.last_used_at,
        created_at=api_key.created_at,
        plaintext_key=plaintext,
    )


async def revoke_api_key(db: AsyncSession, tenant: TenantContext, key_id: UUID) -> None:
    """Revoke an API key belonging to the current tenant."""
    result = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.tenant_id == tenant.tenant_id)
    )
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")
    api_key.is_active = False
    await db.commit()
