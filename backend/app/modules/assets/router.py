"""Aggregated HTTP router for Agent Assets (Skills, Knowledge Bases, MCP)."""

from fastapi import APIRouter

from app.modules.assets.knowledge.router import router as knowledge_router
from app.modules.assets.mcp.router import router as mcp_router
from app.modules.assets.skills.router import router as skills_router

router = APIRouter(prefix="/assets", tags=["assets"])
router.include_router(skills_router)
router.include_router(knowledge_router)
router.include_router(mcp_router)
