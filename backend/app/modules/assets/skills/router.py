"""HTTP routes for Skill CRUD and version management."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.assets.skills import service
from app.modules.assets.skills.schemas import (
    SkillCreateRequest,
    SkillResponse,
    SkillUpdateRequest,
)
from app.modules.auth.deps import get_current_tenant

router = APIRouter(prefix="/skills", tags=["assets:skills"])


@router.get("/ping")
async def skills_ping() -> dict[str, str]:
    """Health ping confirming skills router is mounted."""
    return {"module": "assets.skills", "status": "ready"}


@router.post("", response_model=SkillResponse, status_code=status.HTTP_201_CREATED)
async def create_skill(
    payload: SkillCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> SkillResponse:
    skill = await service.create_skill(db, tenant, payload)
    return SkillResponse.model_validate(skill)


@router.get("", response_model=list[SkillResponse])
async def list_skills(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[SkillResponse]:
    skills = await service.list_skills(db, tenant)
    return [SkillResponse.model_validate(s) for s in skills]


@router.get("/{skill_id}", response_model=SkillResponse)
async def get_skill(
    skill_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> SkillResponse:
    skill = await service.get_skill(db, tenant, skill_id)
    return SkillResponse.model_validate(skill)


@router.patch("/{skill_id}", response_model=SkillResponse)
async def update_skill(
    skill_id: UUID,
    payload: SkillUpdateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> SkillResponse:
    skill = await service.update_skill(db, tenant, skill_id, payload)
    return SkillResponse.model_validate(skill)


@router.delete("/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_skill(
    skill_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    await service.delete_skill(db, tenant, skill_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
