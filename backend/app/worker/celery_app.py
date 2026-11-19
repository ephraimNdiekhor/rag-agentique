from celery import Celery

from app.core.config import settings

MAX_RETRIES = 3

celery = Celery(
    "rag_agentique",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.worker.tasks"],
)
celery.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_max_retries=MAX_RETRIES,
    task_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
)
