"""SEC-06 fault injection: the offline ScriptedProvider with scripted faults."""

from __future__ import annotations

from app.agent.llm_port import LLMError, LLMMessage, LLMResponse, ToolSpec
from app.agent.providers.scripted import ScriptedProvider
from app.app_data import AppData


class FaultInjectingProvider:
    """Implements ``LLMPort`` structurally. Each item in ``queue`` replaces one
    LLM call: an ``LLMResponse`` is returned as the model's answer, an
    exception is raised, and ``None`` hands that call to the ScriptedProvider.
    With ``fail_always`` set, every call raises ``LLMError`` (an outage)."""

    def __init__(self, app_data: AppData) -> None:
        self._scripted = ScriptedProvider(app_data)
        self.queue: list[LLMResponse | Exception | None] = []
        self.fail_always = False
        self.calls = 0

    def complete(
        self, *, system: str, messages: list[LLMMessage], tools: list[ToolSpec]
    ) -> LLMResponse:
        self.calls += 1
        if self.fail_always:
            raise LLMError("simulated outage")
        if self.queue:
            item = self.queue.pop(0)
            if isinstance(item, Exception):
                raise item
            if item is not None:
                return item
        return self._scripted.complete(system=system, messages=messages, tools=tools)
