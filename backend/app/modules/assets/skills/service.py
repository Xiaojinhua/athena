"""Skill catalog CRUD and runtime Progressive Disclosure lookup service."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.assets.skills.models import Skill
from app.modules.assets.skills.schemas import SkillCreateRequest, SkillUpdateRequest


async def create_skill(
    db: AsyncSession, tenant: TenantContext, payload: SkillCreateRequest
) -> Skill:
    existing = await db.execute(
        select(Skill).where(Skill.tenant_id == tenant.tenant_id, Skill.slug == payload.slug)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Skill slug '{payload.slug}' already exists in this tenant.",
        )

    skill = Skill(
        tenant_id=tenant.tenant_id,
        name=payload.name.strip(),
        slug=payload.slug.strip(),
        description=payload.description.strip(),
        instructions_md=payload.instructions_md,
        resources=payload.resources,
    )
    db.add(skill)
    await db.commit()
    await db.refresh(skill)
    return skill


async def list_skills(db: AsyncSession, tenant: TenantContext) -> list[Skill]:
    result = await db.execute(
        select(Skill).where(Skill.tenant_id == tenant.tenant_id).order_by(Skill.created_at.desc())
    )
    return list(result.scalars().all())


async def get_skill(db: AsyncSession, tenant: TenantContext, skill_id: UUID) -> Skill:
    result = await db.execute(
        select(Skill).where(Skill.id == skill_id, Skill.tenant_id == tenant.tenant_id)
    )
    skill = result.scalar_one_or_none()
    if skill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found.")
    return skill


async def get_skills_by_ids(
    db: AsyncSession, tenant: TenantContext, skill_ids: list[UUID]
) -> list[Skill]:
    if not skill_ids:
        return []
    result = await db.execute(
        select(Skill).where(
            Skill.tenant_id == tenant.tenant_id,
            Skill.id.in_(skill_ids),
            Skill.is_enabled.is_(True),
        )
    )
    return list(result.scalars().all())


async def update_skill(
    db: AsyncSession, tenant: TenantContext, skill_id: UUID, payload: SkillUpdateRequest
) -> Skill:
    skill = await get_skill(db, tenant, skill_id)
    changed_content = False
    if payload.name is not None:
        skill.name = payload.name.strip()
    if payload.description is not None:
        skill.description = payload.description.strip()
    if payload.instructions_md is not None:
        skill.instructions_md = payload.instructions_md
        changed_content = True
    if payload.resources is not None:
        skill.resources = payload.resources
        changed_content = True
    if payload.is_enabled is not None:
        skill.is_enabled = payload.is_enabled
    if changed_content:
        skill.version += 1
    await db.commit()
    await db.refresh(skill)
    return skill


async def delete_skill(db: AsyncSession, tenant: TenantContext, skill_id: UUID) -> None:
    skill = await get_skill(db, tenant, skill_id)
    await db.delete(skill)
    await db.commit()
