"""Deterministic fake LLM for tests.

Tests script a sequence of expected PlanOutputs. The fake pops them in order on
each `plan()` call. Summaries return a fixed string. This keeps the headline
reschedule test fast and predictable.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from app.agent.schema import PlanOutput


class FakeLLM:
    def __init__(self, scripted_plans: Iterable[PlanOutput] = ()) -> None:
        self._queue: deque[PlanOutput] = deque(scripted_plans)
        self._summary_responses: deque[str] = deque()
        self.calls: list[tuple[str, str]] = []  # (system, user) pairs for assertions

    def enqueue(self, plan: PlanOutput) -> None:
        self._queue.append(plan)

    def enqueue_summary(self, text: str) -> None:
        self._summary_responses.append(text)

    async def plan(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_output_tokens: int = 800,
    ) -> PlanOutput:
        self.calls.append((system_prompt, user_prompt))
        if not self._queue:
            raise RuntimeError("FakeLLM: no scripted PlanOutput available; tests must enqueue them.")
        return self._queue.popleft()

    async def summarize(
        self,
        *,
        prompt: str,
        temperature: float = 0.2,
        max_output_tokens: int = 300,
    ) -> str:
        if self._summary_responses:
            return self._summary_responses.popleft()
        return "(no summary)"
