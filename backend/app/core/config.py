from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "QuestGen Backend"
    env: str = "local"
    api_v1_prefix: str = "/v1"
    cors_origins: str = (
        "http://localhost:3000,"
        "http://localhost:3001,"
        "http://127.0.0.1:3000,"
        "http://127.0.0.1:3001"
    )

    data_dir: str = "backend_data"
    sqlite_path: str = "backend_data/app.db"
    file_store: str = "backend_data/files"
    books_dir: str = "backend_data/books"
    log_dir: str = "backend_data/logs"

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/0"
    celery_worker_concurrency: int = 1

    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "questgen_chunks"

    grobid_enabled: bool = False
    grobid_url: str = "http://localhost:8070"
    grobid_timeout_seconds: int = 60

    pymupdf_enabled: bool = True
    pix2tex_enabled: bool = False
    pix2tex_max_images_per_page: int = 2

    allow_local_ingest: bool = False

    openai_api_key: str | None = None
    openai_model: str = "gpt-4o"
    openai_embed_model: str = "text-embedding-3-small"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-1.5-pro-latest"
    gemini_embed_model: str = "text-embedding-004"

    request_timeout_seconds: int = 120

    chunk_min_tokens: int = 512
    chunk_max_tokens: int = 1024
    chunk_overlap_tokens: int = 128
    embedding_batch_size: int = 64
    max_context_chunks: int = 20
    keyword_weight: float = 0.35
    vector_weight: float = 0.65

    ocr_enabled: bool = True
    ocr_lang: str = "eng"
    ocr_min_text_chars: int = 30

    log_prompts: bool = True
    log_responses: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
