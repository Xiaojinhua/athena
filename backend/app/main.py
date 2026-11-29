"""FastAPI application entrypoint for Athena Agent Platform."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import Base, dispose_engine, get_engine
from app.core.redis import close_redis
from app.modules.agent_config import models as _agent_config_models  # noqa: F401
from app.modules.agent_config.router import router as agent_config_router
from app.modules.assets.knowledge import models as _knowledge_models  # noqa: F401
from app.modules.assets.mcp import models as _mcp_models  # noqa: F401
from app.modules.assets.router import router as assets_router
from app.modules.assets.skills import models as _skills_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.auth.router import router as auth_router
from app.modules.evaluation import models as _eval_models  # noqa: F401
from app.modules.evaluation.router import router as evaluation_router
from app.modules.observability import models as _obs_models  # noqa: F401
from app.modules.observability.router import router as observability_router
from app.modules.runtime import models as _runtime_models  # noqa: F401
from app.modules.runtime.router import router as runtime_router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage startup and graceful shutdown of shared async resources."""
    settings = get_settings()
    if settings.app_env == "development":
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    yield
    await close_redis()
    await dispose_engine()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title="Athena Agent Platform",
        version="0.1.0",
        debug=settings.app_debug,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz", tags=["system"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name}

    api_prefix = "/api/v1"
    app.include_router(auth_router, prefix=api_prefix)
    app.include_router(agent_config_router, prefix=api_prefix)
    app.include_router(assets_router, prefix=api_prefix)
    app.include_router(runtime_router, prefix=api_prefix)
    app.include_router(evaluation_router, prefix=api_prefix)
    app.include_router(observability_router, prefix=api_prefix)

    return app


app = create_app()
