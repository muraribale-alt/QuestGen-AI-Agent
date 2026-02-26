from __future__ import annotations

import sys

from celery import Celery

from app.core.config import settings


celery_app = Celery(
    "questgen_worker",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.autodiscover_tasks(["app.worker"])

worker_pool = "solo" if sys.platform.startswith("win") else "prefork"

celery_app.conf.update(
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    worker_concurrency=settings.celery_worker_concurrency,
    worker_pool=worker_pool,
    broker_connection_retry_on_startup=True,
)
