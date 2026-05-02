"""Anthropic Claude LLM client — Haiku 4.5 with tool-use structured output and prompt caching."""

from __future__ import annotations

import anthropic
from anthropic import AsyncAnthropic

from app.agent.schema import PlanOutput
from app.logging import get_logger
from app.settings import get_settings

log = get_logger(__name__)

DEFAULT_MODEL = "claude-haiku-4-5"

_PLAN_TOOL_NAME = "emit_plan"
_PLAN_TOOL_DESCRIPTION = (
    "Emit the agent's plan for this turn. You MUST call this tool exactly once "
    "with all fields populated, including intent, intent_confidence, reasoning, "
    "and action. Do not respond with prose."
)


class AnthropicLLM:
    """Implements the LLMClient Protocol using Anthropic Claude Haiku 4.5.

    Structured output is enforced via tool-use: the model is forced to call a
    single ``emit_plan`` tool whose ``input_schema`` matches PlanOutput. The
    Anthropic API rejects tool inputs that don't conform, so the kind of
    "missing required field" failure we saw with Llama on Groq cannot reach
    application code. We re-validate via Pydantic on receipt for type safety.

    Prompt caching is applied to the system prompt — agent turns within a
    thread share the same large system prompt, so the second+ turn pays a
    fraction of the cost on the cached prefix.
    """

    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        api_key = get_settings().anthropic_api_key
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        self._model = model
        self._client = AsyncAnthropic(api_key=api_key)
        self._plan_input_schema = PlanOutput.model_json_schema()

    async def plan(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_output_tokens: int = 800,
    ) -> PlanOutput:
        try:
            response = await self._client.messages.create(
                model=self._model,
                max_tokens=max_output_tokens,
                temperature=temperature,
                system=[
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": user_prompt}],
                tools=[
                    {
                        "name": _PLAN_TOOL_NAME,
                        "description": _PLAN_TOOL_DESCRIPTION,
                        "input_schema": self._plan_input_schema,
                    }
                ],
                tool_choice={"type": "tool", "name": _PLAN_TOOL_NAME},
            )
        except anthropic.APIStatusError as e:
            log.error(
                "anthropic.plan.api_error",
                status=e.status_code,
                body=str(e)[:400],
            )
            raise

        log.info(
            "anthropic.plan.usage",
            model=self._model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            cache_read=response.usage.cache_read_input_tokens or 0,
            cache_write=response.usage.cache_creation_input_tokens or 0,
        )

        for block in response.content:
            if block.type == "tool_use" and block.name == _PLAN_TOOL_NAME:
                return PlanOutput.model_validate(block.input)

        log.error(
            "anthropic.plan.no_tool_use",
            stop_reason=response.stop_reason,
            content_types=[b.type for b in response.content],
        )
        raise RuntimeError(
            f"Anthropic did not emit the {_PLAN_TOOL_NAME} tool "
            f"(stop_reason={response.stop_reason})"
        )

    async def summarize(
        self,
        *,
        prompt: str,
        temperature: float = 0.2,
        max_output_tokens: int = 300,
    ) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=max_output_tokens,
            temperature=temperature,
            messages=[{"role": "user", "content": prompt}],
        )
        for block in response.content:
            if block.type == "text":
                return block.text.strip()
        return ""
