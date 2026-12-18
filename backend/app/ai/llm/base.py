"""Provider-neutral LLM interface.

Callers build an LLMRequest; a provider turns it into a vendor call and returns an
LLMResponse. Business numbers are never produced here — prompts receive computed facts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

ErrorKind = Literal["auth", "rate_limit", "timeout", "connection", "refusal", "bad_output", "config", "api"]


@dataclass
class LLMRequest:
    prompt_name: str
    prompt_version: str
    system: str
    user: str
    schema: dict[str, Any] | None = None   # JSON Schema for the expected object
    max_tokens: int = 4000
    context: dict[str, Any] = field(default_factory=dict)  # structured inputs (used by the mock provider)


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop_reason: str | None = None
    served_by: str | None = None  # model that actually answered (e.g. after a refusal fallback)


class LLMError(Exception):
    def __init__(self, kind: ErrorKind, message: str):
        super().__init__(message)
        self.kind = kind


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, req: LLMRequest) -> LLMResponse: ...
