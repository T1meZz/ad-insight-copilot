"""Deterministic offline provider.

It does NOT imitate a model's reasoning. Each prompt registers a handler that builds
a templated JSON object from the structured inputs in LLMRequest.context. Everything it
produces is labelled "Mock LLM" in the UI and in evaluation runs.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.ai.llm.base import LLMRequest, LLMResponse

MockHandler = Callable[[LLMRequest], dict[str, Any]]
_HANDLERS: dict[str, MockHandler] = {}


def register_mock(prompt_name: str) -> Callable[[MockHandler], MockHandler]:
    def deco(fn: MockHandler) -> MockHandler:
        _HANDLERS[prompt_name] = fn
        return fn
    return deco


@register_mock("connection_test")
def _ping(req: LLMRequest) -> dict[str, Any]:
    return {"ok": True, "message": "Mock LLM is active. Outputs are templates, not model-generated."}


class MockProvider:
    name = "mock"

    def __init__(self, model: str = "mock-template-v1"):
        self.model = model

    def complete(self, req: LLMRequest) -> LLMResponse:
        handler = _HANDLERS.get(req.prompt_name)
        payload = handler(req) if handler else {"note": f"No mock template registered for prompt '{req.prompt_name}'."}
        text = json.dumps(payload)
        return LLMResponse(text=text, provider=self.name, model=self.model,
                           input_tokens=None, output_tokens=None, stop_reason="end_turn", served_by=self.model)
