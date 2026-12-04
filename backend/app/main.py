from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings
from app.db import Base, make_engine, make_sessionmaker
from app.routers import orders


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    # FastAPI's native OpenTelemetry is off: we export no telemetry, its log records
    # include validation-error messages (which can contain PHI), and its logs path
    # crashes with opentelemetry-api 1.46 (get_logger signature change).
    app = FastAPI(
        title="GenHealth Order Intake",
        version="0.1.0",
        telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False},
    )
    app.state.settings = settings

    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    app.state.engine = engine
    app.state.sessionmaker = make_sessionmaker(engine)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(orders.router)
    return app

