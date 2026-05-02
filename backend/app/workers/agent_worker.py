"""Agent worker — RQ worker process entrypoint.

Runs `app.agent.loop.AgentTurn.run(thread_id, message_id)` per inbound message.
The full agent loop is wired in Phase 4; for now this provides the entrypoint
and the run-loop that `python -m app.workers.agent_worker` starts.
"""

from __future__ import annotations

import asyncio

from redis import Redis
from rq import SimpleWorker

from app.logging import configure_logging, get_logger
from app.settings import get_settings, load_app_config
from app.workers.queue import QUEUE_NAME, _redis

log = get_logger(__name__)

_LOOP: asyncio.AbstractEventLoop | None = None


def _get_or_create_loop() -> asyncio.AbstractEventLoop:
    """Return a process-wide persistent event loop, creating it on first use.

    Lazy init (rather than setup in ``main()``) is required because
    ``python -m app.workers.agent_worker`` runs this file as ``__main__``,
    while RQ resolves the job target by its qualified name and re-imports
    the module as ``app.workers.agent_worker`` — two distinct module
    objects with separate globals. Initializing here guarantees the loop
    lives in whichever module instance the running job is using.
    """

    global _LOOP
    if _LOOP is None:
        _LOOP = asyncio.new_event_loop()
        asyncio.set_event_loop(_LOOP)
    return _LOOP


def run_turn(*, thread_id: str, message_id: str) -> None:
    """RQ-invoked task. Delegates to the async agent loop.

    Uses a persistent event loop owned by the worker process so the
    SQLAlchemy async engine's connection pool stays bound to a single
    live loop across jobs.
    """

    loop = _get_or_create_loop()
    loop.run_until_complete(
        _run_turn_async(thread_id=thread_id, message_id=message_id)
    )


async def _run_turn_async(*, thread_id: str, message_id: str) -> None:
    # Imported here to keep import cycles tame.
    from app.agent.loop import AgentTurn

    log.info("agent.turn.run.start", thread_id=thread_id, message_id=message_id)
    turn = AgentTurn.from_default()
    await turn.run(thread_id=thread_id, message_id=message_id)
    log.info("agent.turn.run.done", thread_id=thread_id, message_id=message_id)


def main() -> None:
    s = get_settings()
    configure_logging(env=s.env, log_level=s.log_level)
    try:
        load_app_config()
    except FileNotFoundError:
        log.warning("config.missing", path=s.config_yaml_path)

    conn: Redis = _redis()
    # SimpleWorker avoids fork() — friendlier inside containers.
    worker = SimpleWorker([QUEUE_NAME], connection=conn)
    log.info("agent.worker.starting", queue=QUEUE_NAME)
    worker.work(with_scheduler=False)


if __name__ == "__main__":
    main()
