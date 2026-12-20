# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI application entrypoint (port 8000)."""

from __future__ import annotations

import hmac
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src.presentation.api.v1.routes_board_dna import router as board_dna_router
from src.presentation.api.v1.routes_discovery import router as discovery_router
from src.presentation.api.v1.routes_documents import router as documents_router
from src.presentation.api.v1.routes_extractions import router as extractions_router
from src.presentation.api.v1.routes_generation import router as generation_router
from src.presentation.api.v1.routes_local_llm import router as local_llm_router
from src.presentation.api.v1.routes_providers import router as providers_router
from src.presentation.api.v1.routes_questions import router as questions_router
from src.presentation.api.v1.routes_rag import router as rag_router
from src.presentation.api.v1.routes_workspace import router as workspace_router
from src.presentation.dependencies import (
    ServiceContainer,
    build_container,
    check_sqlite_health,
    set_container,
)


def create_app(container: ServiceContainer | None = None) -> FastAPI:
    resolved = container or build_container()
    set_container(resolved)
    resolved.assets_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="Exam Engine Backend",
        version="0.1.0",
        description="Agnostic exam & answer-key extraction API",
    )
    default_origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://[::1]:3000",
    ]
    extra_origins = [
        o.strip()
        for o in os.getenv("CORS_ALLOW_ORIGINS", "").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(dict.fromkeys([*default_origins, *extra_origins])),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "Accept",
            "X-Requested-With",
            "X-API-Key",
        ],
    )

    @app.middleware("http")
    async def optional_api_token_guard(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        expected = os.getenv("LLM_QUIZ_API_TOKEN", "").strip()
        path = request.url.path
        if (
            expected
            and request.method != "OPTIONS"
            and path.startswith("/api/v1/")
            and path != "/api/v1/health"
        ):
            auth_header = request.headers.get("Authorization", "")
            bearer = (
                auth_header[7:].strip()
                if auth_header.lower().startswith("bearer ")
                else ""
            )
            provided = bearer or request.headers.get("X-API-Key", "").strip()
            if not provided or not hmac.compare_digest(provided, expected):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Token de API inválido ou ausente."},
                )
        return await call_next(request)

    @app.middleware("http")
    async def add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        return response
    app.mount(
        "/assets",
        StaticFiles(directory=str(Path(resolved.assets_dir))),
        name="assets",
    )

    @app.get("/health")
    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        db_ok = check_sqlite_health(resolved.db_path)
        return {
            "status": "ok",
            "database": "ok" if db_ok else "error",
            "version": "1.0.0",
        }

    app.include_router(board_dna_router)
    app.include_router(discovery_router)
    app.include_router(documents_router)
    app.include_router(extractions_router)
    app.include_router(questions_router)
    app.include_router(providers_router)
    app.include_router(rag_router)
    app.include_router(generation_router)
    app.include_router(workspace_router)
    app.include_router(local_llm_router)
    return app


app = create_app()
