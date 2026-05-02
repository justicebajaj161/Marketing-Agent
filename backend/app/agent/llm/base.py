"""LLM Protocol. The agent loop depends on this, never on a concrete client."""

from __future__ import annotations

from typing import Protocol

from app.agent.schema import PlanOutput


class LLMClient(Protocol):
    """Returns a structured PlanOutput. Implementations: Gemini, fake-for-tests."""

    async def plan(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_output_tokens: int = 800,
    ) -> PlanOutput:
        ...

    async def summarize(
        self,
        *,
        prompt: str,
        temperature: float = 0.2,
        max_output_tokens: int = 300,
    ) -> str:
        ...
