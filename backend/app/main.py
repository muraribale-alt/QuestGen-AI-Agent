from __future__ import annotations

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.storage.db import initialize_db


def create_app() -> FastAPI:
    # -------------------------
    # Setup
    # -------------------------
    setup_logging()
    initialize_db()

    os.makedirs(settings.file_store, exist_ok=True)
    os.makedirs(settings.books_dir, exist_ok=True)
    os.makedirs(settings.log_dir, exist_ok=True)

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
    )
    print("API PREFIX:API PREFIX:API PREFIX:API PREFIX:API PREFIX:", settings.api_v1_prefix)
    # -------------------------
    # CORS Configuration
    # -------------------------
    # Parse CORS origins from .env
    origins = []

    if settings.cors_origins:
        origins = [
            origin.strip().strip('"').strip("'")
            for origin in settings.cors_origins.split(",")
            if origin.strip()
        ]

    # Fallback for local development
    if settings.env == "local":
        origins = [
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ]

    if not origins:
        # Safety fallback
        origins = ["http://localhost:3001"]

    print("ENV:", settings.env)
    print("CORS ORIGINS:", origins)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        ],
        allow_credentials=True,  # required if frontend sends cookies/auth
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # -------------------------
    # Routers
    # -------------------------
    raw_prefix = settings.api_v1_prefix or "/v1"
    api_prefix = raw_prefix.strip().strip('"').strip("'")
    if not api_prefix.startswith("/"):
        api_prefix = f"/{api_prefix}"
    if api_prefix == "/":
        api_prefix = "/v1"
    app.include_router(api_router, prefix=api_prefix)
    if api_prefix != "/v1":
        app.include_router(api_router, prefix="/v1")

    return app


app = create_app()