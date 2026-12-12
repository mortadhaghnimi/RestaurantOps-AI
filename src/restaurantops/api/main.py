"""FastAPI entrypoint for RestaurantOps."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from restaurantops import __version__
from restaurantops.api.routes.api_v1 import router as api_v1_router
from restaurantops.api.runtime import runtime
from restaurantops.config import get_settings
from restaurantops.db.session import init_db
from restaurantops.metrics.prometheus_metrics import metrics_app, setup_metrics

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Fail closed before serving traffic when production secrets are missing/weak.
    from restaurantops.security.credentials import assert_production_credentials

    assert_production_credentials(
        app_env=settings.app_env,
        api_key=settings.api_key,
        jwt_secret=settings.jwt_secret,
        manager_auth_enabled=settings.manager_auth_enabled,
        manager_password=settings.manager_password,
    )
    init_db()
    setup_metrics()
    # Auto-start real webcam (or synthetic) for the live dashboard
    source = (settings.default_video_source or "webcam").lower()
    if settings.synthetic_demo:
        source = "synthetic"
    if source in {"webcam", "synthetic", "file"}:
        try:
            runtime.start(source=source)
            logger.info("Pipeline auto-started source=%s", source)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to auto-start pipeline (source=%s)", source)
    yield
    runtime.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Real-time restaurant operational intelligence API. "
            "Events distinguish observed detections from inferred candidates."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_v1_router)
    if settings.prometheus_enabled:
        app.mount("/metrics", metrics_app)

    @app.get("/")
    def root():
        return {
            "name": settings.app_name,
            "version": __version__,
            "docs": "/docs",
            "health": "/api/v1/health",
        }

    return app


app = create_app()


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "restaurantops.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.app_env == "development",
    )


if __name__ == "__main__":
    run()
