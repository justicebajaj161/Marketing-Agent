"""Redis Queue (RQ) wrapper for agent-turn jobs.

Why RQ rather than rolling our own asyncio queue:
    * Decouples the api process from the worker process.
    * Persistent (Redis) — surviving restarts means in-flight inbound work isn't lost.
    * Built-in retries, failure visibility, dead-letter via `failed_job_registry`.

The handler function lives in app.workers.agent_worker.run_turn so that it imports
cleanly inside the worker process.
"""

from __future__ import annotations

from functools import lru_cache

from redis import Redis
from rq import Queue, Retry

from app.logging import get_logger
from app.settings import get_settings

log = get_logger(__name__)

QUEUE_NAME = "agent-turns"


@lru_cache
def _redis() -> Redis:
    return Redis.from_url(get_settings().redis_url)


@lru_cache
def _queue() -> Queue:
    return Queue(QUEUE_NAME, connection=_redis(), default_timeout=120)


def enqueue_agent_turn(*, thread_id: str, message_id: str) -> str:
    """Push an agent-turn job onto the queue. Returns the job id."""

    job = _queue().enqueue(
        "app.workers.agent_worker.run_turn",
        kwargs={"thread_id": thread_id, "message_id": message_id},
        retry=Retry(max=2, interval=[5, 30]),
        job_id=f"turn-{message_id}",
        result_ttl=600,
        failure_ttl=86400,
    )
    log.info("agent.turn.enqueued", thread_id=thread_id, message_id=message_id, job_id=job.id)
    return job.id
