"""Rolling thread summarizer.

Refresh `Thread.summary` every N turns so the prompt's context stays bounded as
threads grow. Writes the summary back into the Thread row.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm.base import LLMClient
from app.db.models import Message, Thread
from app.domain.enums import Direction
from app.logging import get_logger
from app.settings import AppConfig

log = get_logger(__name__)


def _render_for_summary(messages: list[Message]) -> str:
    lines: list[str] = []
    for m in messages:
        direction = "PROSPECT" if m.direction == Direction.INBOUND.value else "AGENT"
        body = (m.body_text or "").strip()
        lines.append(f"[{direction}] {body}")
    return "\n\n".join(lines)


async def maybe_refresh_summary(
    *,
    session: AsyncSession,
    thread: Thread,
    messages: list[Message],
    cfg: AppConfig,
    llm: LLMClient,
) -> None:
    """Called per turn. Updates Thread.summary every cfg.llm.summarize_every_n_turns turns."""
    n = max(1, cfg.llm.summarize_every_n_turns)
    if (len(messages) % n) != 0:
        return
    if not messages:
        return

    transcript = _render_for_summary(messages[-n * 2 :])  # last 2 windows for context
    prompt = (
        "Summarize the following email exchange in 100 words or less. Preserve specific "
        "numbers (rates, hours, dates), names, and emotional tone. No preamble — just the summary.\n\n"
        f"{transcript}"
    )
    try:
        summary = await llm.summarize(prompt=prompt, temperature=cfg.llm.summary_temperature)
    except Exception as e:  # noqa: BLE001
        log.warning("agent.summary.failed", thread_id=str(thread.id), error=str(e))
        return
    thread.summary = summary.strip()
    await session.flush()
    log.info("agent.summary.refreshed", thread_id=str(thread.id), len=len(summary))
